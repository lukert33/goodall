#!/usr/bin/env python3
"""Check that every AI-authored commit names the seat that made it.

Why this exists. Goodall is built from seats (ADR 0032), and a seat's history
is only as good as the record of what it did. An agent ends each commit
message with a trailer, `Seat: <name> (<key>)`: the name the seat chose for
itself, and the fixed key of its area. A convention like that slips, so it is
checked in two places.

Who calls it.

- The git commit-message hook `.beads/hooks/commit-msg`, as each commit is
  made, with the file holding the message:

      python3 tools/seat_trailer.py check-message <file>

  A wrong message is cheap to fix at that moment and costly afterwards, when
  it takes a rebase and a forced push.

- The `seat-trailers` job in `.github/workflows/quality-gates.yml`, over the
  commits of a pull request, as the backstop for a commit made where the
  hook was not installed:

      python3 tools/seat_trailer.py check-range <base> <head>

Both exit 0 when nothing is wrong and 1 when a commit must be fixed.

Design decisions a reader would otherwise have to reverse-engineer:

- A commit counts as AI-authored when its message has a `Co-Authored-By`
  trailer, because AGENTS.md ("Git") requires every AI-authored commit to
  keep one. The owner's own commits have none and need no seat.
- The coordinator's key is accepted beside the seats' (ADR 0045), though it
  has no charter: it is the one session that commits without holding a seat.
- The key is what is checked: it must be one of the seats that has a charter
  in `docs/seats/`. The name is whatever the seat was called at the time, so
  a seat can change its name without any list of old names to keep.
- The check proves the seat exists, not that it made the commit. Proving
  that would need a record tying each worktree to a seat (ADR 0032).
- Only commits authored on or after the day seats began are judged in a
  range. Pull requests opened before then hold commits made without seats.
  The hook judges every commit it sees, since those are all new.
- A check that cannot run does not stop a commit: an unreadable message file
  is reported and allowed. The pull request check still runs.
- It runs under whichever `python3` git finds, which on a Mac may be an old
  one, so it avoids newer syntax and library names. Standard library only,
  and it calls `subprocess` directly: this file is repository tooling, not
  part of the `goodall` package, so the package's runner gateway (AGENTS.md
  invariant 9) does not apply to it.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parent.parent
CHARTERS_DIRECTORY = REPOSITORY_ROOT / "docs" / "seats"

# Git accepts any capitalization of a trailer's name.
AI_TRAILER = re.compile(r"^co-authored-by:", re.IGNORECASE | re.MULTILINE)
# `Seat: Lark (capture)`: a name, then the key in brackets, alone on a line.
SEAT_TRAILER = re.compile(r"^Seat: (?P<name>[^()\n]*[^()\s])\s+\((?P<key>[^()\n]+)\)\s*$", re.MULTILINE)

# The coordinator (ADR 0045) holds no seat and so has no charter, yet it commits
# small fixes to a seat's branch and signs them `Seat: Coordinator (coordinator)`.
# Its key is accepted here, and it is not a seat: `seat_keys()` stays the charters.
COORDINATOR_KEY = "coordinator"

# 2026-12-04T00:00:00Z, in seconds since 1970: the day after the last pull
# request that built seats. A commit authored before it needs no trailer.
SEATS_BEGAN_AT = 1796342400

# The problem named when a commit has no seat trailer at all. Kept as a constant
# because the refusal adds advice for a consulting session only for this case.
NO_SEAT_PROBLEM = "it has a Co-Authored-By trailer and no seat"

EXIT_PROBLEM = 1
EXIT_USAGE_ERROR = 2


def seat_keys() -> list[str]:
    """The seats that exist: one for each charter."""
    return sorted(charter.stem for charter in CHARTERS_DIRECTORY.glob("*.md"))


def without_comment_lines(message: str) -> str:
    """Drop the lines git drops when a message comes from an editor."""
    kept_lines = [line for line in message.splitlines() if not line.startswith("#")]
    return "\n".join(kept_lines)


def problem_with_message(message: str) -> str:
    """Why a commit message is refused, or "" when it is fine."""
    message = without_comment_lines(message)
    if not AI_TRAILER.search(message):
        return ""

    keys = seat_keys()
    trailers = list(SEAT_TRAILER.finditer(message))
    if not trailers:
        return NO_SEAT_PROBLEM
    for trailer in trailers:
        if trailer.group("key") not in keys and trailer.group("key") != COORDINATOR_KEY:
            return f"it names a seat that does not exist, `{trailer.group('key')}`"
    return ""


def what_to_do_without_a_seat() -> str:
    """Advice for a session that holds no seat, which is the likely reader of a no-seat refusal.

    The hook cannot tell a seat that forgot its trailer from a consulting
    session (ADR 0040), which holds no seat and commits nothing, so the
    message speaks to both rather than invite the second to invent a seat.
    """
    return (
        "If you hold no seat, you are a consulting session (ADR 0040): it makes no commits, so do not invent a "
        "seat. Discard this commit and file an issue for the seat whose charter covers the work, with no assignee:\n"
        '  bd create "<title>" -l seat:<key> -l filed-by-consulting'
    )


def what_to_add() -> str:
    return (
        "An AI-authored commit names the seat that made it (ADR 0032). Add this line to the end of the message, "
        "above the Co-Authored-By trailer:\n"
        "  Seat: <your name> (<key>)\n"
        f"The keys are: {', '.join(seat_keys())}. Your name is the one your seat chose; "
        "`python3 tools/seat.py roster` shows it. A subagent uses the seat of the agent that directs it. "
        f"The coordinator (ADR 0045) signs `Seat: Coordinator ({COORDINATOR_KEY})`."
    )


# --- One message, for the git hook --------------------------------------------


def check_message(message_file: Path) -> int:
    try:
        message = message_file.read_text()
    except OSError as error:
        print(
            f"seat_trailer.py: the commit message could not be read ({error}), so the seat was not checked. "
            "The commit is allowed; the pull request check will look again.",
            file=sys.stderr,
        )
        return 0

    problem = problem_with_message(message)
    if problem:
        advice = what_to_add()
        if problem == NO_SEAT_PROBLEM:
            advice += "\n" + what_to_do_without_a_seat()
        print(f"Commit refused: {problem}.\n{advice}\nThen commit again.", file=sys.stderr)
        return EXIT_PROBLEM
    return 0


# --- A range of commits, for the pull request check ----------------------------


def run_git(arguments: list[str]) -> tuple[bool, str]:
    """Run git here and return (succeeded, its output or its complaint)."""
    completed = subprocess.run(["git", *arguments], capture_output=True, text=True, check=False)
    if completed.returncode != 0:
        return False, completed.stderr.strip()
    return True, completed.stdout


def check_range(base: str, head: str) -> int:
    succeeded, output = run_git(["log", "--format=%H %at", f"{base}..{head}"])
    if not succeeded:
        print(
            f"Could not list the commits from {base} to {head}: {output}\n"
            "In a workflow, check out the whole history (`fetch-depth: 0` on actions/checkout). "
            "By hand, run `git fetch origin` and give two commits that exist here.",
            file=sys.stderr,
        )
        return EXIT_PROBLEM

    commits_to_fix: list[str] = []
    for line in output.splitlines():
        commit_id, authored_at = line.split()
        if int(authored_at) < SEATS_BEGAN_AT:
            continue
        succeeded, message = run_git(["show", "--no-patch", "--format=%B", commit_id])
        if not succeeded:
            print(f"Could not read commit {commit_id}: {message}\nRun the check again.", file=sys.stderr)
            return EXIT_PROBLEM
        problem = problem_with_message(message)
        if problem:
            subject = message.splitlines()[0] if message.strip() else "(no message)"
            commits_to_fix.append(f"  {commit_id[:12]}  {subject}  ({problem})")

    if not commits_to_fix:
        print("Every AI-authored commit names its seat.")
        return 0

    print(
        "These commits must name the seat that made them:\n" + "\n".join(commits_to_fix) + f"\n{what_to_add()}\n"
        "Reword each one with `git rebase` onto the base branch, then `git push --force-with-lease`. "
        "The commit-message hook in `.beads/hooks/` catches this as a commit is made, where it is installed.",
        file=sys.stderr,
    )
    return EXIT_PROBLEM


def main(arguments: list[str]) -> int:
    if len(arguments) == 2 and arguments[0] == "check-message":
        return check_message(Path(arguments[1]))
    if len(arguments) == 3 and arguments[0] == "check-range":
        return check_range(arguments[1], arguments[2])
    print(
        "Usage: seat_trailer.py check-message <file>\n       seat_trailer.py check-range <base> <head>",
        file=sys.stderr,
    )
    return EXIT_USAGE_ERROR


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

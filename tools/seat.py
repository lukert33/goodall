#!/usr/bin/env python3
"""The seat command: wake a seat, name it, release it, and list the roster.

Why this exists. Goodall is built from seats (ADR 0032): lasting roles, one
for each area, that an agent works from. An agent that takes a seat needs
the seat's charter, the handoff note the last holder left, and the seat's
work in progress, and the seat must be marked as held so that a second agent
session cannot take it at the same time. This command does that.

Who calls it. Any agent, in any tool, from the repository root:

    python3 tools/seat.py roster
    python3 tools/seat.py wake <key> --session <agent session id>
    python3 tools/seat.py name <key> <name>
    python3 tools/seat.py release <key>

and the Claude Code hook `.claude/hooks/seat_wake.py`, which runs
`session-start` when an agent session begins. Everything this command prints
is written for the agent to read.

Design decisions a reader would otherwise have to reverse-engineer:

- A seat's state lives on one Beads issue, `goodall-seat-<key>`. Its title
  is the name the seat chose, its comments are the handoff notes, and its
  metadata says which agent session holds it. Beads is used because its
  database is shared by every worktree: a file in git would be seen only on
  its own branch (ADR 0032).
- The issue's status is `deferred` for good. A seat is never finished, and
  `deferred` keeps it out of `bd ready`, which lists work to pick up.
  Whether the seat is held is in the metadata, not the status, so that
  nothing Beads does with claims and leases can free a seat by surprise.
- The agent session id is whatever the caller passes. Claude Code's own
  session id is used there; another tool may pass any text that stays the
  same for the length of its agent session. The id lets the same session
  wake its seat again after a compaction, and lets a second one be refused.
- A comment that begins with "[seat]" is this command's own marker (a
  release with no handoff note), not a handoff note.
- The four seats are listed here and the charters are read from
  `docs/seats/`. A test (`tests/repository/test_seat_charters.py`) keeps the two the
  same.
- Standard library only, and it calls `subprocess` directly. This file is
  repository tooling, not part of the `goodall` package, so the package's
  runner gateway (AGENTS.md invariant 9) does not apply to it.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parent.parent
CHARTERS_DIRECTORY = REPOSITORY_ROOT / "docs" / "seats"

SEAT_KEYS = ["analysis", "capture", "foundations", "setup-and-surfaces"]

# How this command is written in what it prints, so an agent can copy it.
COMMAND = "python3 tools/seat.py"

MARKER_PREFIX = "[seat]"
BEADS_TIMEOUT_SECONDS = 30

EXIT_ERROR = 1
EXIT_USAGE_ERROR = 2


class SeatProblem(Exception):
    """Something the caller has to act on. Its text says what to do next."""


@dataclass
class Seat:
    """What Beads holds about one seat."""

    key: str
    name: str  # "" until the seat has chosen one
    held_session: str  # "" when nobody holds the seat
    held_since: str
    held_worktree: str

    @property
    def issue_id(self) -> str:
        return issue_id_for(self.key)

    @property
    def is_held(self) -> bool:
        return self.held_session != ""


# --- Beads -------------------------------------------------------------------


def issue_id_for(seat_key: str) -> str:
    return f"goodall-seat-{seat_key}"


def title_before_a_name_is_chosen(seat_key: str) -> str:
    return f"The {seat_key} seat (not yet named)"


def run_bd(arguments: list[str]) -> tuple[bool, str, str]:
    """Run `bd` and return (succeeded, standard output, standard error)."""
    try:
        completed = subprocess.run(
            ["bd", *arguments], capture_output=True, text=True, timeout=BEADS_TIMEOUT_SECONDS, check=False
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return False, "", str(error)
    return completed.returncode == 0, completed.stdout, completed.stderr.strip()


def bd_or_problem(arguments: list[str]) -> str:
    """Run `bd`, and turn a failure into a problem that says what to do."""
    succeeded, output, complaint = run_bd(arguments)
    if not succeeded:
        raise SeatProblem(
            f"Beads could not answer (`bd {arguments[0]}`): {complaint or 'no reason given'}\n"
            "Run `bd doctor` to see what is wrong with the Beads database, fix that, and run this again."
        )
    return output


def read_seat(seat_key: str) -> Seat:
    """Read a seat from its Beads issue, making the issue the first time."""
    succeeded, output, complaint = run_bd(["show", issue_id_for(seat_key), "--json"])
    if not succeeded:
        if "not found" not in complaint:
            # Anything but "no such issue" is Beads itself failing.
            bd_or_problem(["show", issue_id_for(seat_key), "--json"])
        create_seat_issue(seat_key)
        output = bd_or_problem(["show", issue_id_for(seat_key), "--json"])

    issue = json.loads(output)[0]
    metadata = issue.get("metadata") or {}
    title = str(issue.get("title") or "")
    name = "" if title == title_before_a_name_is_chosen(seat_key) else title
    return Seat(
        key=seat_key,
        name=name,
        held_session=str(metadata.get("held_session") or ""),
        held_since=str(metadata.get("held_since") or ""),
        held_worktree=str(metadata.get("held_worktree") or ""),
    )


def create_seat_issue(seat_key: str) -> None:
    description = (
        f"The lasting record of the {seat_key} seat (ADR 0032, charter at docs/seats/{seat_key}.md). "
        "Its title is the name the seat chose, and its comments are the seat's handoff notes. "
        "It is never closed. Leave the seat a message by adding a comment."
    )
    bd_or_problem(
        [
            "create",
            title_before_a_name_is_chosen(seat_key),
            "--id",
            issue_id_for(seat_key),
            "-t",
            "chore",
            "-s",
            "deferred",
            "-l",
            "seat",
            "-d",
            description,
            "--silent",
        ]
    )


def read_comments(seat_key: str) -> list[str]:
    """Every comment on the seat's issue, oldest first."""
    comments = json.loads(bd_or_problem(["comments", issue_id_for(seat_key), "--json"]))
    return [str(comment.get("text") or "") for comment in comments]


def add_comment(seat_key: str, text: str) -> None:
    """Add a comment from a file, so no quoting can change the text."""
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as comment_file:
        comment_file.write(text)
    try:
        bd_or_problem(["comments", "add", issue_id_for(seat_key), "-f", comment_file.name])
    finally:
        Path(comment_file.name).unlink(missing_ok=True)


def issues_in_progress(seat_key: str) -> list[str]:
    """One line for each issue the seat has in progress."""
    issues = json.loads(bd_or_problem(["list", "--assignee", seat_key, "--status", "in_progress", "--json"]))
    lines: list[str] = []
    for issue in issues:
        lines.append(f"- {issue.get('id')}: {issue.get('title')}")
    return lines


# --- Charters ----------------------------------------------------------------


def charter_text(seat_key: str) -> str:
    charter = CHARTERS_DIRECTORY / f"{seat_key}.md"
    try:
        return charter.read_text()
    except OSError as error:
        raise SeatProblem(
            f"The charter for the {seat_key} seat could not be read ({error}).\n"
            f"Run this from a checkout that has docs/seats/{seat_key}.md, such as one cut from the current main."
        ) from error


def charter_summary(seat_key: str) -> str:
    """The charter's opening paragraph, on one line."""
    summary_lines: list[str] = []
    for line in charter_text(seat_key).splitlines()[1:]:
        if line.startswith("## "):
            break
        if line.strip():
            summary_lines.append(line.strip())
        elif summary_lines:
            break
    return " ".join(summary_lines)


# --- What the agent is told --------------------------------------------------


def latest_handoff_note(comments: list[str]) -> tuple[str, bool]:
    """Return (the latest handoff note, whether a later session left none).

    A release marker that comes after the latest note means the agent
    session that followed that note ended without writing its own.
    """
    note = ""
    ended_without_a_note = False
    for comment in comments:
        if comment.startswith(MARKER_PREFIX):
            ended_without_a_note = True
        else:
            note = comment
            ended_without_a_note = False
    return note, ended_without_a_note


def describe_name(seat: Seat) -> str:
    if seat.name:
        return seat.name
    return "not yet named"


def roster_lines(seats: list[Seat]) -> list[str]:
    lines: list[str] = []
    for seat in seats:
        held = f"held since {seat.held_since}" if seat.is_held else "free"
        lines.append(f"- {seat.key} ({describe_name(seat)}, {held}): {charter_summary(seat.key)}")
    return lines


def wake_text(seat: Seat) -> str:
    """Everything an agent needs on taking a seat."""
    comments = read_comments(seat.key)
    note, ended_without_a_note = latest_handoff_note(comments)
    in_progress = issues_in_progress(seat.key)
    name_in_trailer = seat.name if seat.name else "<your name>"

    parts: list[str] = []
    if seat.name:
        parts.append(f"You hold the {seat.key} seat for this agent session. Your name is {seat.name}.")
    else:
        parts.append(
            f"You hold the {seat.key} seat for this agent session. The seat has no name yet. Choosing one is "
            f'your first act: pick a name you like and run `{COMMAND} name {seat.key} "<name>"`. It is yours to '
            "keep or change, and it goes on every commit you make."
        )

    parts.append("## Your charter\n\n" + charter_text(seat.key).strip())

    handoff = "## The latest handoff note\n\n"
    if ended_without_a_note:
        handoff += (
            "The last agent session in this seat ended without a handoff note. Do not trust the note below to "
            "be current: rebuild where the work stands from `git log`, the open pull requests and Beads.\n\n"
        )
    handoff += note.strip() if note else "No handoff note yet. You are the first to hold this seat."
    parts.append(handoff)

    progress = "## Your issues in progress\n\n"
    progress += "\n".join(in_progress) if in_progress else "None."
    parts.append(progress)

    other_seats = [read_seat(seat_key) for seat_key in SEAT_KEYS if seat_key != seat.key]
    parts.append("## The other seats\n\n" + "\n".join(roster_lines(other_seats)))

    parts.append(
        "## Working from this seat\n\n"
        f"- Take an issue with `bd update <issue id> -a {seat.key} -s in_progress`, so the seat's key is its "
        "assignee.\n"
        f"- End every commit message with the trailer `Seat: {name_in_trailer} ({seat.key})`, above the "
        "Co-Authored-By trailer.\n"
        "- A small, necessary change outside your area is allowed if the pull request says so. Anything larger "
        "is an issue for the seat whose area it is. If a request belongs to another seat, say so; the owner may "
        "insist.\n"
        "- A subagent you start holds no seat. Its work counts as yours.\n"
        f"- Leave another seat a message with `bd comments add {issue_id_for('<key>')} -f <file>`.\n"
        "- To end: write a handoff note that someone with no memory of this work could continue from, add it "
        f"with `bd comments add {seat.issue_id} -f <file>`, and tell the owner, who releases the seat with "
        f"`{COMMAND} release {seat.key}`."
    )
    return "\n\n".join(parts)


# --- The subcommands ----------------------------------------------------------


def now_in_utc() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def wake(seat_key: str, session: str, worktree: Path) -> str:
    """Mark the seat as held by this agent session and return what to tell it."""
    seat = read_seat(seat_key)
    if seat.is_held and seat.held_session != session:
        raise SeatProblem(
            f"The {seat_key} seat is already held: agent session {seat.held_session} has had it since "
            f"{seat.held_since}, in {seat.held_worktree}. A seat is held by one agent session at a time "
            "(ADR 0032).\n"
            "Tell the person. They can wait for that session to hand off, or, if it is gone, free the seat "
            f"with `{COMMAND} release {seat_key}`. Until then do not work as this seat."
        )
    if not seat.is_held:
        bd_or_problem(
            [
                "update",
                seat.issue_id,
                "--set-metadata",
                f"held_session={session}",
                "--set-metadata",
                f"held_since={now_in_utc()}",
                "--set-metadata",
                f"held_worktree={worktree}",
            ]
        )
    return wake_text(seat)


def name_seat(seat_key: str, name: str) -> str:
    """Give a seat the name it chose. The name becomes its issue's title."""
    name = name.strip() if "\n" not in name else name
    if not name or "\n" in name or "(" in name or ")" in name:
        raise SeatProblem(
            "A seat's name is one line of text with no brackets, because it is written into the commit "
            f'trailer `Seat: <name> ({seat_key})`. Choose another and run `{COMMAND} name {seat_key} "<name>"`.'
        )
    for other_key in SEAT_KEYS:
        if other_key == seat_key:
            continue
        other = read_seat(other_key)
        if other.name.lower() == name.lower():
            raise SeatProblem(
                f"The {other_key} seat is already called {other.name}. Each seat's name is its own: choose "
                f'another and run `{COMMAND} name {seat_key} "<name>"`.'
            )
    seat = read_seat(seat_key)
    bd_or_problem(["update", seat.issue_id, "--title", name])
    return f"The {seat_key} seat is now called {name}. End commit messages with `Seat: {name} ({seat_key})`."


def release(seat_key: str) -> str:
    """Free a seat whose agent session ended without handing off."""
    seat = read_seat(seat_key)
    if not seat.is_held:
        return f"The {seat_key} seat is not held. Nothing to release."
    add_comment(
        seat_key,
        f"{MARKER_PREFIX} Released by hand at {now_in_utc()}. Agent session {seat.held_session}, which had held "
        f"the seat since {seat.held_since} in {seat.held_worktree}, left no handoff note.",
    )
    bd_or_problem(
        [
            "update",
            seat.issue_id,
            "--unset-metadata",
            "held_session",
            "--unset-metadata",
            "held_since",
            "--unset-metadata",
            "held_worktree",
        ]
    )
    return f"The {seat_key} seat is free. Its record says that agent session {seat.held_session} left no note."


def roster() -> str:
    seats = [read_seat(seat_key) for seat_key in SEAT_KEYS]
    return "The seats goodall is built from (ADR 0032):\n" + "\n".join(roster_lines(seats))


def session_start(session: str, seat_key: str, worktree: Path) -> str:
    """What an agent session is told as it begins.

    Three cases: the session was launched as a seat; it already holds one
    (Claude Code starts a session again after a compaction or a resume); or
    it holds none yet and must take one when the first prompt arrives.
    """
    if seat_key:
        return wake(seat_key, session, worktree)

    seats = [read_seat(key) for key in SEAT_KEYS]
    for seat in seats:
        if seat.held_session == session:
            return wake(seat.key, session, worktree)

    return (
        "Every agent session that works on goodall holds one seat (ADR 0032). This one holds none yet.\n\n"
        + "\n".join(roster_lines(seats))
        + "\n\nWhen the person's first prompt arrives, take the seat whose charter covers it: run "
        f"`{COMMAND} wake <key> --session {session}`, say in the first line of your reply which seat you took, "
        "and work from what the command prints. If the person names a seat, take that one. If no charter "
        "covers the request, take foundations and say that a charter may need amending. If the seat is held, "
        "tell the person and take no other. A subagent takes no seat."
    )


# --- The command line ----------------------------------------------------------


def parse_arguments(arguments: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="seat.py", description="Wake, name, release and list goodall's seats.")
    subcommands = parser.add_subparsers(dest="subcommand", required=True)

    subcommands.add_parser("roster", help="List every seat, its name and whether it is held.")

    wake_parser = subcommands.add_parser("wake", help="Take a seat for this agent session.")
    wake_parser.add_argument("seat")
    wake_parser.add_argument("--session", required=True, help="This agent session's id.")

    name_parser = subcommands.add_parser("name", help="Give a seat the name it chose.")
    name_parser.add_argument("seat")
    name_parser.add_argument("name")

    release_parser = subcommands.add_parser("release", help="Free a seat whose agent session left no note.")
    release_parser.add_argument("seat")

    start_parser = subcommands.add_parser("session-start", help="What the session-start hook runs.")
    start_parser.add_argument("--session", required=True)
    start_parser.add_argument("--seat", default="", help="The seat the session was launched as, if any.")

    return parser.parse_args(arguments)


def main(arguments: list[str]) -> int:
    parsed = parse_arguments(arguments)

    seat_key = getattr(parsed, "seat", "")
    if seat_key and seat_key not in SEAT_KEYS:
        print(f"There is no {seat_key} seat. The seats are: {', '.join(SEAT_KEYS)}.", file=sys.stderr)
        return EXIT_USAGE_ERROR

    worktree = Path.cwd().resolve()
    try:
        if parsed.subcommand == "roster":
            print(roster())
        elif parsed.subcommand == "wake":
            print(wake(seat_key, parsed.session, worktree))
        elif parsed.subcommand == "name":
            print(name_seat(seat_key, parsed.name))
        elif parsed.subcommand == "release":
            print(release(seat_key))
        elif parsed.subcommand == "session-start":
            print(session_start(parsed.session, seat_key, worktree))
    except SeatProblem as problem:
        print(str(problem), file=sys.stderr)
        return EXIT_ERROR
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

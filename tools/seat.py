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
    python3 tools/seat.py handoff <key> --session <id> --note-file <file>
    python3 tools/seat.py release <key>

and two Claude Code hooks: `.claude/hooks/seat_wake.py` runs `session-start`
when an agent session begins, and `.claude/hooks/seat_session_end.py` runs
`session-end` when one ends. Everything this command prints is written for
the agent to read.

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
- A comment that begins with "[seat]" is this command's own marker, not a
  handoff note. It records that an agent session gave up the seat and left
  no note: it ended (`how=ended`), or the owner released the seat by hand
  (`how=released`). The marker's first line is written for this command to
  read back, and the sentence after it for a person.
- A session that ended can come back: Claude Code ends a session when its
  window closes and can resume the same one later. If the seat is still
  free and nothing has been written since, the returning session is given
  its seat again. A seat the owner released by hand is not given back.
- A handoff pushes the Beads database itself. The hook that pushes after an
  agent's `bd` commands does not see the `bd` calls this command makes, and
  a handoff note is the only copy of where the work stands.
- A handoff looks at git before it frees the seat: the checkout the seat
  woke in, and the worktree of each issue the seat has in progress. Work
  that is not committed or not pushed stops the handoff once, and the
  session hands off again with `--loose-ends-noted` when its note covers
  it. Sessions have ended with a finished fix that was never committed and
  a note that called it done; git's own account, kept under the note, is
  what the next holder can trust. Only commits and changed files are
  checked: whether CI passed, or a subagent reported back, is the note's
  to say.
- The seats are listed here and the charters are read from `docs/seats/`.
  A test (`tests/repository/test_seat_command.py`) keeps the two the same.
- It runs under whichever `python3` the hook or the agent finds, which on
  a Mac may be an old one, so it avoids newer syntax and library names.
- Standard library only, and it calls `subprocess` directly. This file is
  repository tooling, not part of the `goodall` package, so the package's
  runner gateway (AGENTS.md invariant 9) does not apply to it.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parent.parent
CHARTERS_DIRECTORY = REPOSITORY_ROOT / "docs" / "seats"

SEAT_KEYS = [
    "analysis",
    "attribution-and-export",
    "capture",
    "factory",
    "foundations",
    "outreach",
    "setup-and-surfaces",
]

# How this command is written in what it prints, so an agent can copy it.
COMMAND = "python3 tools/seat.py"

MARKER_PREFIX = "[seat]"
# How a seat was given up with no handoff note, as written in a marker.
ENDED = "ended"
RELEASED = "released"
MARKER_SESSION = re.compile(r"session=(\S+)")
# What the factory writes in place of a handoff note when a session ends without one. Its first line is a
# marker too (so the seat still counts as having been given up with no note), and its body is what a
# waking session reads as the latest note.
FACTORY_NOTE = "factory-note"
# Beads keeps its database behind one lock, so with six seats, their tests and the factory's loop all
# calling `bd`, a read can wait 20 seconds or more for its turn while using no time of its own
# (2026-12-08). A limit of 30 failed most of the loop's passes; 120 lets a busy read finish.
BEADS_TIMEOUT_SECONDS = 120
GIT_TIMEOUT_SECONDS = 30
# Written under a handoff note by `handoff`, above what git said was left uncommitted or unpushed.
LOOSE_ENDS_HEADING = "Left as it was at this handoff, as git reported it:"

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


# While a factory pass runs, `bd show` and `bd ready` answers are kept here (goodall-fogy). None means
# no pass is running, and nothing is remembered: a long-lived process must never answer from old data.
_pass_memory: dict[tuple[str, ...], tuple[bool, str, str]] | None = None
READS_REMEMBERED_IN_A_PASS = ("show", "ready")
# Reads that change nothing, so they leave the memory as it is. `dolt push` copies the database away.
READS_NOT_REMEMBERED = ("list", "dolt")


@contextmanager
def reading_once() -> Iterator[None]:
    """Answer a repeated `bd show` or `bd ready` from memory for the length of one pass.

    One pass reads each seat's record and queue about ten times, each a process of about half a second
    against the real database. Any other `bd` command empties the memory, so a seat or queue the pass
    changed is read fresh afterwards. Another process's write during the pass is not seen until the next
    pass, which reads again.
    """
    global _pass_memory
    _pass_memory = {}
    try:
        yield
    finally:
        _pass_memory = None


def run_bd(arguments: list[str]) -> tuple[bool, str, str]:
    """Run `bd` and return (succeeded, standard output, standard error)."""
    if _pass_memory is None:
        return run_bd_process(arguments)
    if not arguments or arguments[0] not in READS_REMEMBERED_IN_A_PASS:
        forget_what_a_write_may_change(arguments)
        return run_bd_process(arguments)
    key = tuple(arguments)
    if key not in _pass_memory:
        result = run_bd_process(arguments)
        if not result[0]:
            return result
        _pass_memory[key] = result
    return _pass_memory[key]


def forget_what_a_write_may_change(arguments: list[str]) -> None:
    """Drop the remembered reads a `bd` command may have made stale.

    A command that names one issue (`update`, `close`, `comments add`) drops that issue's `show` and
    every `ready`, whose lists can change with any issue. `create` drops the `ready` lists only: a new
    issue cannot change an old one's record. Anything else is not understood, so everything goes.
    """
    assert _pass_memory is not None
    command = arguments[0] if arguments else ""
    if command in READS_NOT_REMEMBERED or (command == "comments" and arguments[1:2] != ["add"]):
        return
    if command in ("update", "close", "comments") and len(arguments) > 1:
        issue_id = (
            arguments[2] if command == "comments" and arguments[1] == "add" and len(arguments) > 2 else arguments[1]
        )
        target_ids = {issue_id}
    elif command == "create":
        target_ids = set()
    else:
        _pass_memory.clear()
        return
    # Metadata is not what makes an issue ready, so writing only metadata leaves the lists as they were,
    # and the remembered `show` of the issue is patched with the new values instead of read again.
    only_metadata = command == "update" and all(
        argument == "--set-metadata" or arguments[index - 1] == "--set-metadata"
        for index, argument in enumerate(arguments[2:], start=2)
    )
    for key in list(_pass_memory):
        if key[0] == "ready" and not only_metadata:
            del _pass_memory[key]
        elif target_ids.intersection(key[1:]):
            if only_metadata and key[0] == "show" and patch_remembered_metadata(key, arguments[2:]):
                continue
            del _pass_memory[key]


def patch_remembered_metadata(key: tuple[str, ...], update_arguments: list[str]) -> bool:
    """Apply `--set-metadata name=value` pairs to a remembered `bd show --json`. False when it cannot."""
    assert _pass_memory is not None
    succeeded, output, complaint = _pass_memory[key]
    try:
        issues = json.loads(output)
        metadata = issues[0].setdefault("metadata", {})
        if metadata is None or not isinstance(metadata, dict):
            return False
        for index, argument in enumerate(update_arguments):
            if argument == "--set-metadata":
                name, _separator, value = update_arguments[index + 1].partition("=")
                metadata[name] = value
    except (ValueError, KeyError, IndexError, AttributeError):
        return False
    _pass_memory[key] = (succeeded, json.dumps(issues), complaint)
    return True


def run_bd_process(arguments: list[str]) -> tuple[bool, str, str]:
    """Start one `bd` process. The only place goodall's tools do."""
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
    show_arguments = ["show", issue_id_for(seat_key), "--json"]
    succeeded, output, complaint = run_bd(show_arguments)
    if not succeeded:
        if "not found" not in complaint:
            # Anything but "no such issue" is Beads itself failing. Keep its own complaint:
            # asking again would throw it away.
            raise SeatProblem(
                f"Beads could not answer (`bd show`): {complaint or 'no reason given'}\n"
                "Run `bd doctor` to see what is wrong with the Beads database, fix that, and run this again."
            )
        create_seat_issue(seat_key)
        output = bd_or_problem(show_arguments)

    return seat_from_issue(seat_key, json.loads(output)[0])


def seat_from_issue(seat_key: str, issue: dict[str, object] | None) -> Seat:
    """A seat from its Beads issue. No issue yet reads as a free seat with no name.

    Split from `read_seat` so a view that has already read every issue (`factory_snapshot`) does not
    ask Beads again, and does not make the issue as a side effect of being looked at.
    """
    if issue is None:
        return Seat(key=seat_key, name="", held_session="", held_since="", held_worktree="")
    metadata = issue.get("metadata") or {}
    assert isinstance(metadata, dict)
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
    succeeded, _output, complaint = run_bd(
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
    if succeeded or "already exists" in complaint:
        # "Already exists" means the earlier "not found" was wrong (a lookup that failed in
        # passing) or another process made the record first. Either way the record is there.
        return
    raise SeatProblem(
        f"Beads could not answer (`bd create`): {complaint or 'no reason given'}\n"
        "Run `bd doctor` to see what is wrong with the Beads database, fix that, and run this again."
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


def issues_queued_for(seat_key: str) -> list[str]:
    """One line for each open issue labeled `seat:<key>`, the owner's way of queuing work for a seat.

    The label says whose queue an issue is in; the assignee says who is working on it now, so a
    queued issue has no assignee until the seat takes it. Only `open` issues are listed: an issue
    the seat has taken is in progress and shows under that heading instead.
    """
    issues = json.loads(bd_or_problem(["list", "--status", "open", "--label", f"seat:{seat_key}", "--json"]))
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


def no_handoff_marker(seat: Seat, how: str) -> str:
    """The comment that records a seat given up with no handoff note."""
    first_line = f"{MARKER_PREFIX} no-handoff session={seat.held_session} at={now_in_utc()} how={how}"
    if how == ENDED:
        sentence = f"Agent session {seat.held_session} ended without a handoff note."
    else:
        sentence = f"The seat was released by hand. Agent session {seat.held_session} left no handoff note."
    return f"{first_line}\n{sentence} It had held the seat since {seat.held_since}, in {seat.held_worktree}."


def session_that_just_ended(comments: list[str]) -> str:
    """The agent session whose ending is the last thing on a seat's record, or "".

    "" when the latest comment is a handoff note, or a release by hand, or
    there is no comment at all.
    """
    if not comments:
        return ""
    latest = comments[-1]
    first_line = latest.splitlines()[0] if latest else ""
    if not first_line.startswith(MARKER_PREFIX) or f"how={ENDED}" not in first_line:
        return ""
    found = MARKER_SESSION.search(first_line)
    return found.group(1) if found else ""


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
            first_line = comment.splitlines()[0]
            if f"{MARKER_PREFIX} {FACTORY_NOTE} " in first_line:
                # Shown like a note, but it was not written by the session, so the seat stays marked.
                note = comment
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


def context_sections(seat: Seat) -> list[str]:
    """The charter, handoff note, issues in progress, queue and other seats.

    Shared by `wake_text` and `read_text`, so a session that only reads a seat sees the same context a
    holder is given.
    """
    comments = read_comments(seat.key)
    note, ended_without_a_note = latest_handoff_note(comments)
    in_progress = issues_in_progress(seat.key)
    queued = issues_queued_for(seat.key)

    parts: list[str] = []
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

    queue = "## Your queue\n\nOpen issues labeled `seat:" + seat.key + "`, waiting for you to take them.\n\n"
    queue += "\n".join(queued) if queued else "None."
    parts.append(queue)

    other_seats = [read_seat(seat_key) for seat_key in SEAT_KEYS if seat_key != seat.key]
    parts.append("## The other seats\n\n" + "\n".join(roster_lines(other_seats)))
    return parts


def wake_text(seat: Seat, session: str) -> str:
    """Everything an agent needs on taking a seat."""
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
    parts.extend(context_sections(seat))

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
        "- To end, hand off. The owner may ask for a handoff, and you may ask the owner for one when your "
        "context is deep or the work has reached a good place to stop. Finish and push your commit, write a "
        "handoff note in whatever style you like, with one test (someone with no memory of this work could "
        f"continue from it), and run `{COMMAND} handoff {seat.key} --session {session} --note-file <file>`. "
        "That keeps the note and frees the seat."
    )
    return "\n\n".join(parts)


def read_only_seat(seat_key: str) -> Seat:
    """A seat as it stands, without making its Beads issue when none exists yet (a read writes nothing)."""
    succeeded, output, complaint = run_bd(["show", issue_id_for(seat_key), "--json"])
    if succeeded:
        return seat_from_issue(seat_key, json.loads(output)[0])
    if "not found" in complaint:
        return seat_from_issue(seat_key, None)
    raise SeatProblem(
        f"Beads could not answer (`bd show`): {complaint or 'no reason given'}\n"
        "Run `bd doctor` to see what is wrong with the Beads database, fix that, and run this again."
    )


def read_text(seat: Seat) -> str:
    """A seat's context for a session that holds no seat (a consulting session, ADR 0040).

    It leaves out what only a holder needs: the claim to hold the seat, the trailer rules and the handoff
    steps. Reading marks nothing held, so the roster and the seat's record are left as they were.
    """
    opening = (
        f"This is a read-only view of the {seat.key} seat. You do not hold it: you may read, report and file "
        "issues, and you make no commits and write no handoff note."
    )
    return "\n\n".join([opening, *context_sections(seat)])


# --- The subcommands ----------------------------------------------------------


def now_in_utc() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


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
    return wake_text(seat, session)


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
    add_comment(seat_key, no_handoff_marker(seat, RELEASED))
    free_seat(seat)
    return f"The {seat_key} seat is free. Its record says that agent session {seat.held_session} left no note."


def free_seat(seat: Seat) -> None:
    """Take the holder off a seat's record."""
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


# --- What a handoff would leave behind ------------------------------------------------


def run_git(arguments: list[str], folder: Path) -> tuple[bool, str]:
    """Run `git` in a folder and return (succeeded, standard output). Never raises."""
    try:
        completed = subprocess.run(
            ["git", *arguments], cwd=folder, capture_output=True, text=True, timeout=GIT_TIMEOUT_SECONDS, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return False, ""
    return completed.returncode == 0, completed.stdout


def ids_of_issues_in_progress(seat_key: str) -> list[str]:
    issues = json.loads(bd_or_problem(["list", "--assignee", seat_key, "--status", "in_progress", "--json"]))
    return [str(issue.get("id")) for issue in issues]


def folders_to_look_in(seat: Seat) -> list[Path]:
    """The checkouts a seat's work is in: where it woke, and the worktree of each issue it has in progress.

    The factory's runner makes a worktree named `factory-<issue id>` for each issue a session takes,
    and `factory-<issue id>-2` for a second attempt (`tools/factory/factory_runner.py`). They are found by
    that name among the worktrees of the repository the seat woke in. A seat that woke outside any
    git checkout has no folders to look in.
    """
    if not seat.held_worktree:
        return []
    woke_in = Path(seat.held_worktree)
    listed, output = run_git(["worktree", "list", "--porcelain"], woke_in)
    if not listed:
        return []

    folders = [woke_in]
    issue_ids = ids_of_issues_in_progress(seat.key)
    for line in output.splitlines():
        if not line.startswith("worktree "):
            continue
        worktree = Path(line[len("worktree ") :])
        for issue_id in issue_ids:
            is_the_issues_own = re.fullmatch(re.escape(f"factory-{issue_id}") + r"(-\d+)?", worktree.name)
            if is_the_issues_own and worktree not in folders:
                folders.append(worktree)
    return folders


def counted(how_many: int, one: str, several: str) -> str:
    return f"1 {one}" if how_many == 1 else f"{how_many} {several}"


def loose_ends_in(folder: Path) -> list[str]:
    """What git says is not committed, or not pushed, in one checkout. One line for each."""
    lines: list[str] = []

    listed, output = run_git(["status", "--porcelain"], folder)
    changed_files = [line for line in output.splitlines() if line.strip()] if listed else []
    if changed_files:
        lines.append(f"{folder}: {counted(len(changed_files), 'file', 'files')} changed and not committed")

    on_a_branch, output = run_git(["symbolic-ref", "--quiet", "--short", "HEAD"], folder)
    if not on_a_branch:
        # No branch: the folder a factory session starts in, which holds no commits of its own.
        return lines
    branch = output.strip()
    # Commits that no branch on any remote has: this also covers a branch that was never pushed.
    counted_them, output = run_git(["rev-list", "--count", "HEAD", "--not", "--remotes"], folder)
    if counted_them and output.strip().isdigit() and int(output.strip()) > 0:
        lines.append(f"{folder}: {counted(int(output.strip()), 'commit', 'commits')} on {branch} not pushed")
    return lines


def loose_ends_of(seat: Seat) -> list[str]:
    lines: list[str] = []
    for folder in folders_to_look_in(seat):
        lines += loose_ends_in(folder)
    return lines


def handoff(seat_key: str, session: str, note_file: Path, loose_ends_noted: bool = False) -> tuple[str, str]:
    """Keep the holder's handoff note and free the seat.

    Returns (what to tell the agent, a warning or ""). The warning is for a
    push that failed: the handoff itself has happened by then.

    Work that is not committed, or committed and not pushed, stops the
    handoff once: sessions have ended with a finished fix in neither state,
    and a note that called the work done. The session either finishes the
    job or says in its note why it did not, and hands off again with
    `--loose-ends-noted`. What git said is then kept under the note, so the
    next holder reads both.
    """
    seat = read_seat(seat_key)
    if seat.held_session != session:
        holder = f"agent session {seat.held_session} holds it" if seat.is_held else "nobody holds it"
        raise SeatProblem(
            f"Agent session {session} does not hold the {seat_key} seat ({holder}), so it cannot hand it off.\n"
            f"Run `{COMMAND} roster` to see who holds what, and hand off the seat this agent session woke."
        )
    try:
        note = note_file.read_text()
    except OSError as error:
        raise SeatProblem(
            f"The handoff note could not be read from {note_file} ({error}).\n"
            "Write the note to a file and give its path with --note-file."
        ) from error
    if not note.strip():
        raise SeatProblem(
            f"The handoff note in {note_file} is empty. Write where the work stands and what you would do next, "
            "so that someone with no memory of it could continue, and run this again."
        )

    loose_ends = loose_ends_of(seat)
    if loose_ends and not loose_ends_noted:
        raise SeatProblem(
            "Not handed off yet: this seat has work that is not committed, or not pushed.\n"
            + "\n".join(f"- {line}" for line in loose_ends)
            + "\nCommit and push what is finished (run the quality gates first), and hand off again. "
            "For anything you are leaving as it is, say in your note what it is and why, then run this "
            "again with --loose-ends-noted."
        )
    if loose_ends:
        note = note.rstrip() + "\n\n" + LOOSE_ENDS_HEADING + "\n" + "\n".join(f"- {line}" for line in loose_ends) + "\n"

    add_comment(seat_key, note)
    free_seat(seat)

    warning = ""
    pushed, _output, complaint = run_bd(["dolt", "push"])
    if not pushed:
        reason = complaint or "no reason given"
        warning = (
            f"Warning: the handoff is done, but the Beads database could not be pushed ({reason}). "
            "The note is not backed up yet: run `bd dolt push` before you finish, and tell the owner."
        )
    return (
        f"Handed off. The note is kept on {seat.issue_id} and the {seat_key} seat is free. "
        "Tell the owner the handoff is done, and do no more work as this seat.",
        warning,
    )


def session_end(session: str) -> None:
    """Free the seat of an agent session that ended without handing off."""
    for seat_key in SEAT_KEYS:
        seat = read_seat(seat_key)
        if seat.held_session == session:
            add_comment(seat_key, no_handoff_marker(seat, ENDED))
            free_seat(seat)


def roster() -> str:
    seats = [read_seat(seat_key) for seat_key in SEAT_KEYS]
    return "The seats goodall is built from (ADR 0032):\n" + "\n".join(roster_lines(seats))


def session_start(session: str, seat_key: str, worktree: Path) -> str:
    """What an agent session is told as it begins.

    Four cases: the session was launched as a seat; it already holds one
    (Claude Code starts a session again after a compaction); it held one,
    ended without handing off and has now been resumed; or it was started
    without `GOODALL_SEAT` and holds none, which makes it a consulting
    session (ADR 0042) and is told so in place of being told to take a seat.
    """
    if seat_key:
        return wake(seat_key, session, worktree)

    seats = [read_seat(key) for key in SEAT_KEYS]
    for seat in seats:
        if seat.held_session == session:
            return wake(seat.key, session, worktree)

    for seat in seats:
        if not seat.is_held and session_that_just_ended(read_comments(seat.key)) == session:
            return (
                "This agent session held the seat before: it ended without a handoff note and has been "
                "resumed, so the seat is yours again. The record keeps the note of that ending.\n\n"
                + wake(seat.key, session, worktree)
            )

    return (
        "This session is consulting (ADR 0040): it was started without `GOODALL_SEAT`, so it holds no seat "
        "(ADR 0042). The seats are:\n\n"
        + "\n".join(roster_lines(seats))
        + "\n\nA consulting session reads files, runs read-only commands, reports on the work, discusses with the "
        "owner, and files Beads issues. It makes no commits, opens no pull requests, writes no handoff note and "
        "changes no issue's assignee or status for a seat. Its first duty is keeping Beads current: update the "
        "issues the conversation changes and file the ones it turns up. Label each issue it files "
        "`seat:<key>` for the seat whose charter covers it and `filed-by-consulting`, and leave the assignee "
        "empty. Where it comments on a seat's issue, the comment begins with the line `**Consulting session:**`.\n\n"
        f"To load a seat's context without taking the seat, run `{COMMAND} read <key>`. Running `factory.py` or "
        "`seat.py` for the owner, answering a question, and a `/factory` command are all consulting work.\n\n"
        "Do not take a seat, and do not run `wake`, unless the owner tells you to take a named one. The owner "
        "opens an implementing session by starting it with `GOODALL_SEAT=<key>` set; if they tell you here to "
        f"implement, say so and take the seat they name with `{COMMAND} wake <key> --session {session}`. "
        "A session the owner started as the coordinator (ADR 0045) holds no seat either. A subagent takes no seat."
    )


# --- The command line ----------------------------------------------------------


def parse_arguments(arguments: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="seat.py", description="Wake, name, release and list goodall's seats.")
    subcommands = parser.add_subparsers(dest="subcommand", required=True)

    subcommands.add_parser("roster", help="List every seat, its name and whether it is held.")

    wake_parser = subcommands.add_parser("wake", help="Take a seat for this agent session.")
    wake_parser.add_argument("seat")
    wake_parser.add_argument("--session", required=True, help="This agent session's id.")

    read_parser = subcommands.add_parser("read", help="Show a seat's context without taking the seat.")
    read_parser.add_argument("seat")

    name_parser = subcommands.add_parser("name", help="Give a seat the name it chose.")
    name_parser.add_argument("seat")
    name_parser.add_argument("name")

    handoff_parser = subcommands.add_parser("handoff", help="Keep your handoff note and free your seat.")
    handoff_parser.add_argument("seat")
    handoff_parser.add_argument("--session", required=True, help="This agent session's id.")
    handoff_parser.add_argument("--note-file", required=True, type=Path, help="The file your note is in.")
    handoff_parser.add_argument(
        "--loose-ends-noted",
        action="store_true",
        help="Hand off with work uncommitted or unpushed, because your note says what it is and why.",
    )

    release_parser = subcommands.add_parser("release", help="Free a seat whose agent session left no note.")
    release_parser.add_argument("seat")

    end_parser = subcommands.add_parser("session-end", help="What the session-end hook runs.")
    end_parser.add_argument("--session", required=True)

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
        elif parsed.subcommand == "read":
            print(read_text(read_only_seat(seat_key)))
        elif parsed.subcommand == "name":
            print(name_seat(seat_key, parsed.name))
        elif parsed.subcommand == "handoff":
            message, warning = handoff(seat_key, parsed.session, parsed.note_file, parsed.loose_ends_noted)
            print(message)
            if warning:
                print(warning, file=sys.stderr)
        elif parsed.subcommand == "release":
            print(release(seat_key))
        elif parsed.subcommand == "session-end":
            session_end(parsed.session)
        elif parsed.subcommand == "session-start":
            print(session_start(parsed.session, seat_key, worktree))
    except SeatProblem as problem:
        print(str(problem), file=sys.stderr)
        return EXIT_ERROR
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

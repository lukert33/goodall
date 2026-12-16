"""The record of which agent sessions' words goodall gave to an agent, and when, kept in the log directory.

The insights command (ADR 0048, Beads goodall-4ev6.11.8) writes it each
time it gives an agent the words of the sessions a person approved. A
later Scout export reads it (Beads goodall-4ev6.11.7), and puts a note in
place of those words when a session that was given reaches the export.
It is here, in export/, so that the export can read it without importing
analysis/ (invariant 8, ADR 0033); the insights command, in analysis/,
may import export/.

The file is `<log directory>/insights/sessions-given.jsonl`, one line for
each session each time it is given, with four keys:

- `version`: the version of the line's shape, SESSIONS_GIVEN_VERSION.
- `app_family`: the family's name as the timeline gives it, `claude`,
  `codex` or `antigravity` (goodall.attribution.session_words).
- `session_id`: the agent app's own id for the session: a Claude session
  id, a Codex thread id, an Antigravity conversation id.
- `given_at`: when goodall gave the words, in UTC to the microsecond,
  ending in `Z`, as the timeline writes times.

Decisions a reader would otherwise reverse-engineer:

- It cannot be rebuilt, since nothing else says what was given, so it
  follows ADR 0028: lines are only ever added, never rewritten; each line
  carries the version of its shape; a reader upgrades an older line in
  memory, one step function per version, in UPGRADES; and a line newer
  than this goodall knows refuses the whole file, because a reader that
  skipped it could put a session's words into an export that should have
  had a note in their place.
- It holds no words, only which session and when.
- A line that cannot be read is a problem, and the others are still read.
  Who reads it decides what a problem means for them.

Standard library only, like the rest of what writes in the log directory.
"""

import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

# The version of a line's shape. Raise it with a step in UPGRADES and a test that reads the older shape.
SESSIONS_GIVEN_VERSION = 1

# Where the record is, inside the log directory.
FOLDER_NAME = "insights"
FILE_NAME = "sessions-given.jsonl"

# The app families a session may be from, by the timeline's names for them.
APP_FAMILIES = ("claude", "codex", "antigravity")

# For each older version, the function that turns a line of it into the next version's shape. None yet.
UPGRADES: dict[int, Callable[[dict[str, Any]], dict[str, Any]]] = {}


class SessionsGivenTooNew(Exception):
    """The record holds a line of a newer shape than this goodall reads; the message says to update goodall."""


@dataclass(frozen=True)
class SessionGiven:
    """One session whose words were given to an agent, and when."""

    app_family: str
    session_id: str
    given_at: datetime


@dataclass
class SessionsGivenRead:
    """Every line of the record that could be read, in the order written, and a problem for each that could not."""

    sessions: list[SessionGiven] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


def sessions_given_file(log_directory: Path) -> Path:
    """Where the record is in a log directory."""
    return log_directory / FOLDER_NAME / FILE_NAME


def record_sessions_given(log_directory: Path, sessions: Iterable[tuple[str, str]], given_at: datetime) -> None:
    """Add a line for each (app family, session id) given at `given_at`. Raises OSError when it cannot be written.

    Raises ValueError, before writing anything, for an app family not in
    APP_FAMILIES or a `given_at` with no time zone.
    """
    if given_at.tzinfo is None:
        raise ValueError("The time sessions were given needs a time zone.")
    lines = []
    for app_family, session_id in sessions:
        if app_family not in APP_FAMILIES:
            raise ValueError(f"Goodall does not know the app family {app_family!r}.")
        line = {
            "version": SESSIONS_GIVEN_VERSION,
            "app_family": app_family,
            "session_id": session_id,
            "given_at": given_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
        }
        lines.append(json.dumps(line) + "\n")
    record_file = sessions_given_file(log_directory)
    record_file.parent.mkdir(parents=True, exist_ok=True)
    with record_file.open("a", encoding="utf-8") as file:
        file.write("".join(lines))


def read_sessions_given(log_directory: Path) -> SessionsGivenRead:
    """Every session given, in the order written; none when there is no record yet.

    Raises SessionsGivenTooNew when a line is of a newer shape than this
    goodall knows, and OSError when the file is there but cannot be read.
    """
    read = SessionsGivenRead()
    record_file = sessions_given_file(log_directory)
    if not record_file.exists():
        return read
    text = record_file.read_text(encoding="utf-8", errors="replace")
    for line_number, line in enumerate(text.splitlines(), start=1):
        if line.strip() == "":
            continue
        session = session_of_line(line, line_number, record_file)
        if isinstance(session, SessionGiven):
            read.sessions.append(session)
        else:
            read.problems.append(session)
    return read


def session_of_line(line: str, line_number: int, record_file: Path) -> SessionGiven | str:
    """One line as a SessionGiven, upgraded to the current shape, or a problem naming the line."""
    problem = f"Line {line_number} of {record_file} could not be read, so goodall cannot say which session it names."
    try:
        fields = json.loads(line)
    except ValueError:
        return problem
    # `type(...) is int`, because JSON's `true` reads as a bool, which Python counts as an int.
    if not isinstance(fields, dict) or type(fields.get("version")) is not int:
        return problem
    version = fields["version"]
    if version > SESSIONS_GIVEN_VERSION:
        raise SessionsGivenTooNew(
            f"Line {line_number} of {record_file} is version {version}, newer than this goodall reads "
            f"({SESSIONS_GIVEN_VERSION}): update goodall, then try again."
        )
    while version < SESSIONS_GIVEN_VERSION:
        # A version with no step was never written by goodall: the line is not one of its own.
        upgrade = UPGRADES.get(version)
        if upgrade is None:
            return problem
        fields = upgrade(fields)
        version += 1
    app_family = fields.get("app_family")
    session_id = fields.get("session_id")
    given_at_text = fields.get("given_at")
    if app_family not in APP_FAMILIES or not isinstance(session_id, str) or not isinstance(given_at_text, str):
        return problem
    try:
        given_at = datetime.fromisoformat(given_at_text)
    except ValueError:
        return problem
    if given_at.tzinfo is None:
        return problem
    return SessionGiven(str(app_family), session_id, given_at)

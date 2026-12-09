"""What agent history is on this Mac: the inventory behind `goodall backfill --dry-run` (Beads issue goodall-1wj.3).

A person who installs goodall has usually worked with Claude Code for weeks
already. The inventory finds the Claude sessions whose transcripts are
still in Claude Code's projects folder, places each in its repository
(goodall.capture.session_repositories), and keeps for each one only what a
listing needs: when its records were written, on which days, and which
application wrote them. It reads in place. It copies nothing and writes
nothing.

Who calls it: `goodall backfill --dry-run` (goodall.capture.backfill_command),
which prints it, and `goodall report` (goodall.analysis.preview_report),
which chooses sessions with the same flags and reads each listed session's
`transcript`. Both take the groups to work on from
`Inventory.listed_histories`. It
lives in `capture/`, so it imports only the standard library, and reaches
git only through the runner (AGENTS.md, invariants 7 and 9).

What is read, and nothing else:

- From each record of a transcript, and of its subagents' transcripts: its
  own top-level `timestamp`, `entrypoint` and `cwd`. Nothing a person or a
  model wrote is read into the inventory, kept or printed.
- From each file the Claude desktop app keeps about a session
  (`~/Library/Application Support/Claude/claude-code-sessions/*/*/local_*.json`):
  `cliSessionId`, `cwd`, `createdAt` and `lastActivityAt`. Its title and
  everything else in it are left alone.

Decisions a reader would otherwise reverse-engineer:

- A session is in range when one of its records carries a time inside the
  range, the same rule that decides whether an agent session belongs to a
  work block (goodall.capture.claude_family.has_record_inside). The file's
  own time decides nothing, with one saving: a file last changed before the
  range began is not opened, because a record from inside the range was
  written inside it or later. Trap: a file brought from another Mac by a
  tool that kept an old modification time would be missed.
- A forked session's transcript begins with copies of its parent's
  records, each still naming the parent's `sessionId`, at the parent's
  times. They are passed over, so a fork is in range by its own records,
  and the preview report, whose timeline leaves the copies out by the same
  rule (docs/attribution/actor-label-rules.md, rule 0), finds the same
  sessions. When no record in a file names its own session (a renamed
  file), none is taken for a copy.
- What is kept about a session is about its records inside the range only:
  a session that ran for three days, asked about for its last day, has one
  active day. So the range found is never wider than the range asked.
- A day is a day in this Mac's local time, for --since, --until and the
  days with activity alike. A range's last day is included whole.
- A session whose transcript is gone is one the desktop app's file names
  and whose id is nowhere in the projects folder. It is in range when the
  time between its `createdAt` and its `lastActivityAt` touches the range.
  It is counted beside its repository's sessions, never among them, since
  nothing of it is left to read.
- A folder given with --repo or --exclude stands for a repository when it
  is that repository's main checkout: then every session of the
  repository matches, from whichever worktree it worked. Every folder,
  that one included, also matches the sessions that worked in it or
  inside it, so a folder that holds several repositories stands for them
  all, and a repository nested in another is chosen with the outer one.
  --exclude wins over --repo. Paths are compared as written, capital
  letters included, so a folder given in the wrong case matches nothing;
  `unmatched_folders` names each given folder that covered no session, so
  the caller can say so rather than show an empty list unexplained.
- A session whose repository goodall could not name (its folder is in no
  repository, is gone and inside no known one, or could not be asked
  about) goes in one group with no folder to its name, `unattributed`.
- Interactive and headless go by `entrypoint`, and only by the three values
  seen so far (docs/capture/source-applications.md): `cli` and
  `claude-desktop` are interactive, `sdk-cli` is headless, and anything
  else is counted as other rather than guessed.
- The same session id in two project folders (a session resumed from
  another folder) is listed once for each, because each has a transcript
  of its own.
- Nothing here raises for a file it cannot read: it becomes one of the
  inventory's `problems`, which name files and never what is in them.
"""

import json
import os
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path

from goodall.capture.claude_family import list_claude_sessions
from goodall.capture.session_repositories import HowFound, RepositoryFinder, read_session_cwd
from goodall.capture.source_applications import zoned_time
from goodall.capture.verbatim_copies import list_files_at
from goodall.core.runner import Runner

# The `entrypoint` values that say which kind of session wrote a record.
INTERACTIVE_ENTRYPOINTS = ("cli", "claude-desktop")
HEADLESS_ENTRYPOINTS = ("sdk-cli",)


def desktop_sessions_folder() -> Path:
    """Where the Claude desktop app keeps a file about each session it started."""
    return Path.home() / "Library" / "Application Support" / "Claude" / "claude-code-sessions"


@dataclass(frozen=True)
class Selection:
    """Which history was asked for.

    - `started_at` is the first moment of the range and `ended_before` the
      first moment after it, each with a time zone; None leaves that end open.
    - `repos` are the only folders to list, when any are given, and
      `excludes` the folders to leave out; all absolute paths, resolved.
    """

    started_at: datetime | None = None
    ended_before: datetime | None = None
    repos: tuple[Path, ...] = ()
    excludes: tuple[Path, ...] = ()

    def holds(self, moment: datetime) -> bool:
        """True when `moment` is inside the range."""
        if self.started_at is not None and moment < self.started_at:
            return False
        return self.ended_before is None or moment < self.ended_before

    def touches(self, first_moment: datetime, last_moment: datetime) -> bool:
        """True when any part of the time between the two moments is inside the range."""
        if self.started_at is not None and last_moment < self.started_at:
            return False
        return self.ended_before is None or first_moment < self.ended_before


@dataclass
class FoundSession:
    """One Claude session with a record inside the range.

    - `transcript` is the session's own transcript,
      `<projects folder>/<project>/<session id>.jsonl`.
    - `cwd` is the folder it worked in, and `repository` that folder's
      repository; None when goodall could not say (`how_found` says why).
    - `entrypoint` is the first one its records name; None when none does.
    - The times and `active_days` are of its records inside the range,
      its subagents' included; the days are in local time.
    """

    id: str
    transcript: Path
    first_record_at: datetime
    last_record_at: datetime
    active_days: set[date]
    entrypoint: str | None
    cwd: Path | None = None
    repository: Path | None = None
    how_found: HowFound = HowFound.UNATTRIBUTED


@dataclass
class GoneSession:
    """A session the Claude desktop app names whose transcript is no longer in the projects folder."""

    id: str
    cwd: Path | None
    created_at: datetime
    last_activity_at: datetime
    repository: Path | None = None


@dataclass
class RepositoryHistory:
    """The sessions of one repository, or, with `repository` None, of the unattributed group."""

    repository: Path | None
    sessions: list[FoundSession] = field(default_factory=list)
    gone_sessions: list[GoneSession] = field(default_factory=list)

    def first_record_at(self) -> datetime | None:
        moments = []
        for session in self.sessions:
            moments.append(session.first_record_at)
        return min(moments, default=None)

    def last_record_at(self) -> datetime | None:
        moments = []
        for session in self.sessions:
            moments.append(session.last_record_at)
        return max(moments, default=None)

    def active_days(self) -> list[date]:
        days: set[date] = set()
        for session in self.sessions:
            days.update(session.active_days)
        return sorted(days)

    def count_with_entrypoint_in(self, entrypoints: Sequence[str]) -> int:
        count = 0
        for session in self.sessions:
            if session.entrypoint in entrypoints:
                count += 1
        return count

    def interactive_session_count(self) -> int:
        return self.count_with_entrypoint_in(INTERACTIVE_ENTRYPOINTS)

    def headless_session_count(self) -> int:
        return self.count_with_entrypoint_in(HEADLESS_ENTRYPOINTS)

    def other_session_count(self) -> int:
        return len(self.sessions) - self.interactive_session_count() - self.headless_session_count()


@dataclass
class Inventory:
    """What `find_history` found.

    - `repositories` is in order of their paths, and holds only
      repositories with something to list.
    - `unattributed` is the one group of sessions whose repository goodall
      could not name; it is always filled, and the caller decides whether
      to show it.
    - `problems` is a sentence for each file or folder that could not be read.
    - `unmatched_folders` are the folders the person gave that covered no
      session in the range.
    """

    repositories: list[RepositoryHistory] = field(default_factory=list)
    unattributed: RepositoryHistory = field(default_factory=lambda: RepositoryHistory(None))
    problems: list[str] = field(default_factory=list)
    unmatched_folders: list[Path] = field(default_factory=list)

    def listed_histories(self, include_unattributed: bool) -> list[RepositoryHistory]:
        """The groups a command given the same flags works on: each repository, then the unattributed group.

        The unattributed group comes last, and only when `--include-unattributed`
        was given and it holds a session or a gone session. `goodall backfill
        --dry-run` lists these groups and `goodall report` reads their sessions,
        so both use this one rule.
        """
        listed = list(self.repositories)
        unattributed = self.unattributed
        if include_unattributed and (unattributed.sessions or unattributed.gone_sessions):
            listed.append(unattributed)
        return listed


def find_history(selection: Selection, runner: Runner, projects_folder: Path, desktop_sessions: Path) -> Inventory:
    """List the Claude sessions on this Mac that `selection` asks for, by repository.

    `projects_folder` is Claude Code's projects folder and `desktop_sessions`
    the desktop app's folder of session files (desktop_sessions_folder);
    either may be missing. Git is asked, through `runner`, which repository
    each session's folder belongs to. Never raises for what it cannot read.
    """
    inventory = Inventory()
    sessions, every_session_id = sessions_in_range(projects_folder, selection, inventory.problems)
    gone_sessions = gone_sessions_in_range(desktop_sessions, every_session_id, selection)

    folders: list[Path] = []
    for session in sessions:
        if session.cwd is not None:
            folders.append(session.cwd)
    for gone_session in gone_sessions:
        if gone_session.cwd is not None:
            folders.append(gone_session.cwd)
    # The folders the person named help place a session whose own folder is gone.
    finder = RepositoryFinder(runner, given_folders=[*selection.repos, *selection.excludes])
    answers = finder.find(folders)

    histories: dict[Path, RepositoryHistory] = {}
    for session in sessions:
        if session.cwd is not None:
            session.repository = answers[session.cwd].repository
            session.how_found = answers[session.cwd].how_found
        if is_selected(session.cwd, session.repository, selection):
            history_of(session.repository, histories, inventory).sessions.append(session)
    for gone_session in gone_sessions:
        if gone_session.cwd is not None:
            gone_session.repository = answers[gone_session.cwd].repository
        if is_selected(gone_session.cwd, gone_session.repository, selection):
            history_of(gone_session.repository, histories, inventory).gone_sessions.append(gone_session)

    for repository in sorted(histories):
        inventory.repositories.append(histories[repository])
    for given_folder in [*selection.repos, *selection.excludes]:
        if given_folder in inventory.unmatched_folders:
            continue
        if not covers_any(given_folder, sessions, gone_sessions):
            inventory.unmatched_folders.append(given_folder)
    return inventory


def covers_any(given_folder: Path, sessions: Sequence[FoundSession], gone_sessions: Sequence[GoneSession]) -> bool:
    """True when a folder the person gave covers at least one session in the range."""
    for session in sessions:
        if folder_stands_for(given_folder, session.cwd, session.repository):
            return True
    for gone_session in gone_sessions:
        if folder_stands_for(given_folder, gone_session.cwd, gone_session.repository):
            return True
    return False


def history_of(
    repository: Path | None, histories: dict[Path, RepositoryHistory], inventory: Inventory
) -> RepositoryHistory:
    """The history to add a session of `repository` to; the unattributed group when it has none."""
    if repository is None:
        return inventory.unattributed
    if repository not in histories:
        histories[repository] = RepositoryHistory(repository)
    return histories[repository]


def is_selected(cwd: Path | None, repository: Path | None, selection: Selection) -> bool:
    """True when a session that worked in `cwd`, of `repository`, is asked for.

    That is: no --exclude folder covers it, and a --repo folder does when any was given.
    """
    for excluded_folder in selection.excludes:
        if folder_stands_for(excluded_folder, cwd, repository):
            return False
    if not selection.repos:
        return True
    for wanted_folder in selection.repos:
        if folder_stands_for(wanted_folder, cwd, repository):
            return True
    return False


def folder_stands_for(given_folder: Path, cwd: Path | None, repository: Path | None) -> bool:
    """True when a folder the person gave covers a session: it is the session's repository, or holds its folder."""
    if repository is not None and repository == given_folder:
        return True
    return cwd is not None and cwd.is_relative_to(given_folder)


def sessions_in_range(
    projects_folder: Path, selection: Selection, problems: list[str]
) -> tuple[list[FoundSession], set[str]]:
    """Every session in the projects folder with a record inside the range, and the id of every session there at all.

    The ids are of every session, in range or not, so a session the desktop
    app names can be told from one whose transcript is gone.
    """
    sessions: list[FoundSession] = []
    every_session_id: set[str] = set()
    for project_folder in folders_in(projects_folder, problems):
        try:
            session_ids = list_claude_sessions(project_folder)
        except OSError as error:
            problems.append(f"Could not look inside {project_folder} ({type(error).__name__}).")
            continue
        for session_id in session_ids:
            every_session_id.add(session_id)
            session = read_session(project_folder, session_id, selection, problems)
            if session is not None:
                sessions.append(session)
    return sessions, every_session_id


def folders_in(folder: Path, problems: list[str]) -> list[Path]:
    """The folders directly inside `folder`, sorted; none when it is not there."""
    found: list[Path] = []
    try:
        with os.scandir(folder) as entries:
            for entry in entries:
                if entry.is_dir(follow_symlinks=False):
                    found.append(Path(entry.path))
    except FileNotFoundError:
        return []
    except OSError as error:
        problems.append(f"Could not look inside {folder} ({type(error).__name__}).")
    return sorted(found)


def read_session(
    project_folder: Path, session_id: str, selection: Selection, problems: list[str]
) -> FoundSession | None:
    """What the inventory keeps of one session; None when it has no record inside the range."""
    record_files = [project_folder / f"{session_id}.jsonl"]
    subagent_files, _ = list_files_at(project_folder, Path(session_id) / "subagents")
    for subagent_file in subagent_files:
        if subagent_file.suffix == ".jsonl":
            record_files.append(project_folder / subagent_file)

    times = RecordTimes()
    for record_file in record_files:
        try:
            read_record_times(record_file, session_id, selection, times)
        except FileNotFoundError:
            # A session with subagents' transcripts and none of its own.
            continue
        except OSError as error:
            problems.append(f"Could not read {record_file} ({type(error).__name__}).")
    if times.first_record_at is None or times.last_record_at is None:
        return None

    session = FoundSession(
        id=session_id,
        transcript=record_files[0],
        first_record_at=times.first_record_at,
        last_record_at=times.last_record_at,
        active_days=times.active_days,
        entrypoint=times.entrypoint,
    )
    for record_file in record_files:
        session.cwd = read_session_cwd(record_file)
        if session.cwd is not None:
            break
    return session


@dataclass
class RecordTimes:
    """What reading a session's records has found so far: see FoundSession."""

    first_record_at: datetime | None = None
    last_record_at: datetime | None = None
    active_days: set[date] = field(default_factory=set)
    entrypoint: str | None = None


def read_record_times(record_file: Path, session_id: str, selection: Selection, times: RecordTimes) -> None:
    """Add to `times` the time of each of `session_id`'s own records in `record_file` that is inside the range.

    Raises OSError when the file cannot be read. A file last changed before
    the range began is not opened, and a record copied from another session
    is passed over (see the module docstring). The file is read as bytes, a
    line at a time, because a record may hold bytes that are not valid text.
    """
    if selection.started_at is not None and record_file.stat().st_mtime < selection.started_at.timestamp():
        return
    own_records: list[tuple[datetime, object]] = []
    copied_records: list[tuple[datetime, object]] = []
    names_own_session = False
    own_session_bytes = session_id.encode()
    with record_file.open("rb") as lines:
        for line in lines:
            # Most record types carry no time, and are passed over without
            # being parsed, unless one may be the first to name this file's
            # own session: a fork never prompted may do so only in a record
            # with no time, and its copies are copies all the same.
            has_time = b'"timestamp"' in line
            may_name_own_session = not names_own_session and own_session_bytes in line
            if not has_time and not may_name_own_session:
                continue
            try:
                record = json.loads(line)
            except (ValueError, RecursionError):
                # RecursionError: a line nested too deeply for the parser.
                continue
            if not isinstance(record, dict):
                continue
            named_session = record.get("sessionId")
            if named_session == session_id:
                names_own_session = True
            if not has_time:
                continue
            moment = zoned_time(record, "timestamp")
            if moment is None or not selection.holds(moment):
                continue
            if isinstance(named_session, str) and named_session != session_id:
                copied_records.append((moment, record.get("entrypoint")))
            else:
                own_records.append((moment, record.get("entrypoint")))
    if not names_own_session:
        own_records.extend(copied_records)
    for moment, entrypoint in own_records:
        add_record_time(times, moment, entrypoint)


def add_record_time(times: RecordTimes, moment: datetime, entrypoint: object) -> None:
    """Count one record, at `moment` and naming `entrypoint`, into what is known of its session."""
    try:
        local_day = moment.astimezone().date()
    except (OverflowError, ValueError, OSError):
        # A time at the very edge of what Python can hold has no local day; it is no record of real work.
        return
    if times.first_record_at is None or moment < times.first_record_at:
        times.first_record_at = moment
    if times.last_record_at is None or moment > times.last_record_at:
        times.last_record_at = moment
    times.active_days.add(local_day)
    if times.entrypoint is None and isinstance(entrypoint, str) and entrypoint != "":
        times.entrypoint = entrypoint


def gone_sessions_in_range(
    desktop_sessions: Path, every_session_id: set[str], selection: Selection
) -> list[GoneSession]:
    """The sessions the desktop app names, in range, whose id is not in `every_session_id`.

    A file that cannot be read, or does not have the four fields in the
    shape expected, is passed over: it is the desktop app's own bookkeeping,
    and goodall claims nothing about a session on the strength of it.
    """
    gone_sessions: list[GoneSession] = []
    seen_ids: set[str] = set()
    try:
        desktop_session_files = sorted(desktop_sessions.glob("*/*/local_*.json"))
    except OSError:
        return []
    for desktop_session_file in desktop_session_files:
        try:
            metadata = json.loads(desktop_session_file.read_bytes())
        except (OSError, ValueError, RecursionError):
            continue
        if not isinstance(metadata, dict):
            continue
        session_id = metadata.get("cliSessionId")
        created_at = moment_from_milliseconds(metadata.get("createdAt"))
        last_activity_at = moment_from_milliseconds(metadata.get("lastActivityAt"))
        if not isinstance(session_id, str) or created_at is None:
            continue
        if last_activity_at is None or last_activity_at < created_at:
            last_activity_at = created_at
        if session_id in every_session_id or session_id in seen_ids:
            continue
        if not selection.touches(created_at, last_activity_at):
            continue
        cwd = metadata.get("cwd")
        folder = None
        if isinstance(cwd, str) and Path(cwd).is_absolute():
            folder = Path(cwd)
        seen_ids.add(session_id)
        gone_sessions.append(GoneSession(session_id, folder, created_at, last_activity_at))
    return gone_sessions


def moment_from_milliseconds(value: object) -> datetime | None:
    """The moment a count of milliseconds since 1970 names, as the desktop app writes times; None for anything else."""
    # Trap: True is an int to Python.
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    try:
        return datetime.fromtimestamp(value / 1000, tz=UTC)
    except (OverflowError, OSError, ValueError):
        return None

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
`transcripts`. Both take the groups to work on from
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
  and that has no transcript anywhere in the projects folder: its id is not
  there, or only as a folder with no transcript in it, own or subagent's
  (Claude Code can leave one holding only `tool-results/`, goodall-98y5).
  It is in range when the time between its `createdAt` and its
  `lastActivityAt` touches the range. It is counted beside its
  repository's sessions, never among them, since nothing of it is left to
  read. When the projects folder or one of its project folders cannot be
  listed, no session is called gone, since any could be in that folder;
  the folder is one of the `problems`.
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
- A session goodall started itself (ADR 0038), such as the one that
  writes a work block summary, sits in the projects folder beside the
  person's. The caller names those it has records of, and each is left
  out of every group and counted (`goodall_started_session_count`), unless
  one of its records inside the range names an interactive entrypoint:
  goodall's own run is headless, so such a record means a person resumed
  it, and the session is then listed whole, as the person's, as a work
  block's copying keeps it. A fork of one (`claude --resume <id>
  --fork-session`) has an id no record names but opens with what goodall
  gave the model, so it is left out and counted too, interactive or not,
  as copying keeps it apart (is_goodall_started_session). Goodall's record
  holds no end time, so the session cannot be split by time. A Codex thread goodall's records name
  is left out the same way (`codex_goodall_started_thread_count`), since a
  thread has no entrypoint to tell a resumed one by. Each is counted only
  when the folders asked for choose it. The inventory reads no settings:
  that is the caller's, so a person can run it before goodall is set up.
- Claude Code sometimes keeps one session's transcript under two project
  folders, both files named for the session (a session resumed from
  another folder, say). A session id is listed once however many project
  folders hold it, because GLOSSARY.md names a Claude session by its id
  (Beads issue goodall-638z). Only the copies with a record inside the
  range are joined: a copy with none adds nothing to what is listed. The
  joined session's times, days and interactive record are of every copy;
  its entrypoint, folder and repository are of the copy in the first
  project folder by path, compared folder by folder, the copy the timeline
  counts a shared entry from (goodall.attribution.human_actions,
  first_transcript_of_each_entry, which capture/ may not import). So
  --repo and --exclude match that copy's folder alone. `transcripts` keeps
  every joined copy's path, so a command that reads the listed sessions
  reads them all.
- Nothing here raises for a file it cannot read: it becomes one of the
  inventory's `problems`, which name files and never what is in them.

Codex threads (Beads issue goodall-1wj.10) are found where the Codex family
finds them for a work block (goodall.capture.codex_family.find_threads),
and kept apart from the Claude sessions, in groups of their own by
repository (listed_thread_histories), because a thread is not a session:
it has no entrypoint, and its subagents are threads of their own.
`goodall report` reads both, and joins the groups of one repository into
one line (goodall-1wj.14). What is read of a rollout file, and
nothing else: each record's own top-level `timestamp` and `type`, and the
`cwd` in the payload of the file's first `session_meta`, which is the
thread's own (a subagent's rollout carries its parent's second). A
subagent's rollout is a thread of its own, so it is counted as one, where a
Claude session's subagents are counted with it.

- A thread is in range when one of its records carries a time inside the
  range, as a Claude session is, with the same saving for a file last
  changed before the range began. The same folder rules, the same
  repository finder and the same unattributed group apply.
- A compressed rollout file (`.jsonl.zst`) is read as a plain one is
  when this Python has `compression.zstd`
  (codex_family.standard_library_zstd, from 3.14), decompressed in memory
  a line at a time (codex_family.compressed_rollout_lines), as a work
  block reads it (goodall-fs9.44). Otherwise, or when the file is cut
  short or damaged, nothing is guessed from it. A thread with no record
  inside the range in a file read, and a compressed file not read that
  may hold one (last changed since the range began, or any compressed
  file when the range has no start), is counted as found and unreadable:
  in no repository and no group, since its folder cannot be read either.
  Trap: a listed thread with a compressed file not read is listed by what
  goodall could read alone (the lines of a damaged file before the damage
  included), so its days may be fewer than it had. Only the
  range's start can rule a compressed file out, so with --until alone
  every such thread is counted, and --repo and --exclude cannot apply.
- A thread kept in two Codex folders is read from the one where it was
  changed last, as for a work block. Trap: when that copy is compressed,
  the other is plain, and this Python cannot read zstd, the thread is
  counted unreadable.

Antigravity conversations (Beads issue goodall-r6f9) are found where the
Antigravity family finds them for a work block
(goodall.capture.antigravity_family): each application folder in
`~/.gemini` (`antigravity/`, `antigravity-cli/`, `antigravity-ide/`), a
conversation for each `brain/<id>/` or `conversations/<id>.db`. What is
read, and nothing else: each step's `created_at`, in the whole transcript
(`transcript_full.jsonl`) and its chunks, read as one stream since a step
can be cut across two of them.

- A conversation is in range when one of its steps carries a time inside
  the range, with the same saving for a file last changed before the range
  began. A line that is not a step with a time is passed over; a file that
  cannot be read is one of the `problems`, naming the file.
- Antigravity keeps no folder for a conversation: nothing in a step says
  where it worked. So a conversation is placed in no repository, and
  --repo, --exclude and --include-unattributed do not choose it: every
  conversation in range is listed, in one group of its own
  (`Inventory.antigravity`), whatever folders were given. It never makes a
  given folder matched or unmatched.
- An application folder that is a symbolic link is not followed, and is
  one of the problems, as for a work block.
- Goodall never starts an Antigravity conversation itself, so none is left
  out as goodall's own.
"""

import contextlib
import json
import os
import stat
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path

from goodall.capture import antigravity_family, claude_family, codex_family
from goodall.capture.claude_family import list_claude_sessions
from goodall.capture.session_repositories import HowFound, RepositoryFinder, read_session_cwd
from goodall.capture.source_applications import AgentSession, read_joined_lines, time_under_key, zoned_time
from goodall.capture.verbatim_copies import list_files_at, status_or_none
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
      `<projects folder>/<project>/<session id>.jsonl`. When Claude Code
      keeps it in more than one project folder, this is the copy in the
      first folder by path, and `transcripts` names every copy with a
      record inside the range, that one first.
    - `cwd` is the folder it worked in, and `repository` that folder's
      repository; None when goodall could not say (`how_found` says why).
      Both are of the copy `transcript` names.
    - `entrypoint` is the first one its records name, in the copy
      `transcript` names; None when none does.
    - `has_interactive_record` is True when any of its records inside the
      range names an interactive entrypoint: a person worked in it.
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
    has_interactive_record: bool = False
    transcripts: list[Path] = field(default_factory=list)

    def __post_init__(self) -> None:
        # A session read from one project folder has one copy, its own transcript.
        if not self.transcripts:
            self.transcripts = [self.transcript]

    def is_in_more_than_one_project_folder(self) -> bool:
        return len(self.transcripts) > 1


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

    def sessions_in_more_than_one_project_folder_count(self) -> int:
        count = 0
        for session in self.sessions:
            if session.is_in_more_than_one_project_folder():
                count += 1
        return count


@dataclass
class FoundThread:
    """One Codex thread with a record inside the range.

    - `cwd` is the folder its own `session_meta` names, and `repository`
      that folder's repository; None when goodall could not say.
    - `folder` is the Codex folder it is kept in (AgentSession.folder),
      which `goodall report` reads it from.
    - The times and `active_days` are of its records inside the range, read
      from the rollout files goodall could read; the days are in local time.
    """

    id: str
    first_record_at: datetime
    last_record_at: datetime
    active_days: set[date]
    cwd: Path | None = None
    repository: Path | None = None
    folder: Path | None = None


@dataclass
class ThreadHistory:
    """The Codex threads of one repository, or, with `repository` None, of the unattributed group."""

    repository: Path | None
    threads: list[FoundThread] = field(default_factory=list)

    def first_record_at(self) -> datetime | None:
        moments = []
        for thread in self.threads:
            moments.append(thread.first_record_at)
        return min(moments, default=None)

    def last_record_at(self) -> datetime | None:
        moments = []
        for thread in self.threads:
            moments.append(thread.last_record_at)
        return max(moments, default=None)

    def active_days(self) -> list[date]:
        days: set[date] = set()
        for thread in self.threads:
            days.update(thread.active_days)
        return sorted(days)


@dataclass
class FoundConversation:
    """One Antigravity conversation with a step inside the range.

    - `application_folder_name` is the folder in `~/.gemini` that holds it
      (`antigravity`, `antigravity-cli` or `antigravity-ide`), and
      `application_folder` that folder's path, which `goodall report` reads
      it from.
    - The times and `active_days` are of its steps inside the range; the
      days are in local time.
    """

    id: str
    application_folder_name: str
    application_folder: Path
    first_record_at: datetime
    last_record_at: datetime
    active_days: set[date]


@dataclass
class ConversationHistory:
    """The Antigravity conversations in range: one group, in no repository, since Antigravity keeps no folder."""

    conversations: list[FoundConversation] = field(default_factory=list)

    def first_record_at(self) -> datetime | None:
        moments = []
        for conversation in self.conversations:
            moments.append(conversation.first_record_at)
        return min(moments, default=None)

    def last_record_at(self) -> datetime | None:
        moments = []
        for conversation in self.conversations:
            moments.append(conversation.last_record_at)
        return max(moments, default=None)

    def active_days(self) -> list[date]:
        days: set[date] = set()
        for conversation in self.conversations:
            days.update(conversation.active_days)
        return sorted(days)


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
      session or thread in the range.
    - `codex_repositories` and `codex_unattributed` are the Codex threads,
      grouped as the Claude sessions are, and `codex_unreadable_thread_count`
      the threads found that only a compressed file goodall could not read
      could place in the range (see the top of this file).
    - `goodall_started_session_count` and `codex_goodall_started_thread_count`
      are the sessions and threads chosen by the folders asked for that
      were left out as goodall's own (see the top of this file).
    - `antigravity` is every Antigravity conversation in the range, whatever
      folders were asked for (see the top of this file).
    """

    repositories: list[RepositoryHistory] = field(default_factory=list)
    unattributed: RepositoryHistory = field(default_factory=lambda: RepositoryHistory(None))
    problems: list[str] = field(default_factory=list)
    unmatched_folders: list[Path] = field(default_factory=list)
    codex_repositories: list[ThreadHistory] = field(default_factory=list)
    codex_unattributed: ThreadHistory = field(default_factory=lambda: ThreadHistory(None))
    codex_unreadable_thread_count: int = 0
    goodall_started_session_count: int = 0
    codex_goodall_started_thread_count: int = 0
    antigravity: ConversationHistory = field(default_factory=ConversationHistory)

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

    def listed_thread_histories(self, include_unattributed: bool) -> list[ThreadHistory]:
        """The groups of Codex threads listed, by the rule of listed_histories."""
        listed = list(self.codex_repositories)
        if include_unattributed and self.codex_unattributed.threads:
            listed.append(self.codex_unattributed)
        return listed


def find_history(
    selection: Selection,
    runner: Runner,
    projects_folder: Path,
    desktop_sessions: Path,
    goodall_started: Collection[tuple[str, str]] = frozenset(),
) -> Inventory:
    """List the Claude sessions, Codex threads and Antigravity conversations on this Mac that `selection` asks for.

    `projects_folder` is Claude Code's projects folder and `desktop_sessions`
    the desktop app's folder of session files (desktop_sessions_folder);
    either may be missing. `goodall_started` holds the agent sessions
    goodall started itself, each as (app family, agent session id), read by
    the caller from goodall's records (goodall.capture.goodall_started_sessions):
    they are left out and counted, by the rule at the top of this file. Codex's folders are found from the environment
    (goodall.capture.codex_family), and Antigravity's from the home folder
    (goodall.capture.antigravity_family). Git is asked, through `runner`, which
    repository each session's folder belongs to. Never raises for what it
    cannot read.
    """
    inventory = Inventory()
    sessions, every_session_id, every_folder_read = sessions_in_range(projects_folder, selection, inventory.problems)
    gone_sessions: list[GoneSession] = []
    # A session in a folder that could not be listed would look gone.
    if every_folder_read:
        gone_sessions = gone_sessions_in_range(desktop_sessions, every_session_id, selection)
    threads, inventory.codex_unreadable_thread_count = threads_in_range(selection, inventory.problems)
    # Antigravity keeps no folder for a conversation, so no folder chooses one.
    inventory.antigravity.conversations = conversations_in_range(selection, inventory.problems)

    folders: list[Path] = []
    for session in sessions:
        if session.cwd is not None:
            folders.append(session.cwd)
    for gone_session in gone_sessions:
        if gone_session.cwd is not None:
            folders.append(gone_session.cwd)
    for thread in threads:
        if thread.cwd is not None:
            folders.append(thread.cwd)
    # The folders the person named help place a session whose own folder is gone.
    finder = RepositoryFinder(runner, given_folders=[*selection.repos, *selection.excludes])
    answers = finder.find(folders)

    histories: dict[Path, RepositoryHistory] = {}
    for session in sessions:
        if session.cwd is not None:
            session.repository = answers[session.cwd].repository
            session.how_found = answers[session.cwd].how_found
        if not is_selected(session.cwd, session.repository, selection):
            continue
        if is_goodall_started_session(session, goodall_started):
            inventory.goodall_started_session_count += 1
            continue
        history_of(session.repository, histories, inventory).sessions.append(session)
    for gone_session in gone_sessions:
        if gone_session.cwd is not None:
            gone_session.repository = answers[gone_session.cwd].repository
        if is_selected(gone_session.cwd, gone_session.repository, selection):
            history_of(gone_session.repository, histories, inventory).gone_sessions.append(gone_session)

    thread_histories: dict[Path, ThreadHistory] = {}
    for thread in threads:
        if thread.cwd is not None:
            thread.repository = answers[thread.cwd].repository
        if not is_selected(thread.cwd, thread.repository, selection):
            continue
        if (codex_family.APP_FAMILY.name, thread.id) in goodall_started:
            inventory.codex_goodall_started_thread_count += 1
            continue
        if thread.repository is None:
            inventory.codex_unattributed.threads.append(thread)
            continue
        if thread.repository not in thread_histories:
            thread_histories[thread.repository] = ThreadHistory(thread.repository)
        thread_histories[thread.repository].threads.append(thread)

    for repository in sorted(histories):
        inventory.repositories.append(histories[repository])
    for repository in sorted(thread_histories):
        inventory.codex_repositories.append(thread_histories[repository])
    for given_folder in [*selection.repos, *selection.excludes]:
        if given_folder in inventory.unmatched_folders:
            continue
        if not covers_any(given_folder, sessions, gone_sessions, threads):
            inventory.unmatched_folders.append(given_folder)
    return inventory


def is_goodall_started_session(session: FoundSession, goodall_started: Collection[tuple[str, str]]) -> bool:
    """True when goodall started `session` itself and no person worked in it in the range, or it forks one.

    Goodall's own run is headless. A person who resumes it afterwards does
    so in a terminal or the app, and from then on the session is theirs
    (ADR 0038), so one interactive record keeps the whole session.

    A fork of one (`claude --resume <id> --fork-session`) has an id of its
    own, so no record names it, but it opens with what goodall gave the
    model, which may hold a note's prose (ADR 0031). It is left out whether
    or not a person worked in it, as copying keeps it apart from
    `transcripts/` whether or not they did
    (agent_session_copies.is_fork_of_goodall_started_session), so the
    inventory counts what a copy would not take as the person's.
    """
    if (claude_family.APP_FAMILY.name, session.id) in goodall_started:
        return not session.has_interactive_record
    if not goodall_started:
        return False
    agent_session = AgentSession(id=session.id, folder=session.transcript.parent)
    forked_from = claude_family.forked_from(agent_session)
    if forked_from is None or (claude_family.APP_FAMILY.name, forked_from) not in goodall_started:
        return False
    return claude_family.opens_as_goodall_run(agent_session)


def covers_any(
    given_folder: Path,
    sessions: Sequence[FoundSession],
    gone_sessions: Sequence[GoneSession],
    threads: Sequence[FoundThread],
) -> bool:
    """True when a folder the person gave covers at least one session or thread in the range."""
    for session in sessions:
        if folder_stands_for(given_folder, session.cwd, session.repository):
            return True
    for gone_session in gone_sessions:
        if folder_stands_for(given_folder, gone_session.cwd, gone_session.repository):
            return True
    for thread in threads:
        if folder_stands_for(given_folder, thread.cwd, thread.repository):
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
) -> tuple[list[FoundSession], set[str], bool]:
    """Every session in the projects folder with a record inside the range, the id of every session with a transcript,
    and whether every folder could be listed.

    A session kept in more than one project folder is one FoundSession,
    joined from its copies in range (merged_session). The ids are of every
    session with a transcript left, in range or not, so a session the
    desktop app names can be told from one whose transcript is gone. A
    session folder with no transcript in it, own or subagent's, is not one
    of them: Claude Code can leave one holding only `tool-results/`
    (goodall-98y5). One whose subagents folder could not be read is, since
    goodall cannot tell. The last value is False when the projects folder
    or one of its project folders could not be listed: then any session
    could look gone, so the caller calls none gone.
    """
    copies_by_id: dict[str, list[FoundSession]] = {}
    every_session_id: set[str] = set()
    problem_count_before = len(problems)
    project_folders = folders_in(projects_folder, problems)
    every_folder_read = len(problems) == problem_count_before
    for project_folder in project_folders:
        try:
            session_ids = list_claude_sessions(project_folder)
        except OSError as error:
            problems.append(f"Could not look inside {project_folder} ({type(error).__name__}).")
            every_folder_read = False
            continue
        for session_id in session_ids:
            record_files, could_not_tell = transcripts_of(project_folder, session_id, problems)
            if record_files or could_not_tell:
                every_session_id.add(session_id)
            copy = read_session(project_folder, session_id, record_files, selection, problems)
            if copy is not None:
                copies_by_id.setdefault(session_id, []).append(copy)
    sessions: list[FoundSession] = []
    for copies in copies_by_id.values():
        sessions.append(merged_session(copies))
    return sessions, every_session_id, every_folder_read


def merged_session(copies: list[FoundSession]) -> FoundSession:
    """One session from the copies of it that Claude Code keeps in different project folders.

    The copy in the first project folder by path decides the entrypoint and
    the folder; the times, days and interactive record are of every copy
    (see the top of this file). Paths are compared folder by folder, as the
    timeline compares them, not as one string: as a string `/a/b-c` comes
    before `/a/b/c`, because `-` sorts before `/`, but folder by folder `b`
    comes before `b-c`. Called before any repository is found, so the
    repository is found from the chosen copy's folder alone.
    """
    by_path = sorted(copies, key=lambda copy: copy.transcript.parts)
    first_copy = by_path[0]
    session = FoundSession(
        id=first_copy.id,
        transcript=first_copy.transcript,
        first_record_at=first_copy.first_record_at,
        last_record_at=first_copy.last_record_at,
        active_days=set(),
        entrypoint=first_copy.entrypoint,
        cwd=first_copy.cwd,
    )
    # Filled from every copy below, the first copy's own included.
    session.transcripts = []
    for copy in by_path:
        session.first_record_at = min(session.first_record_at, copy.first_record_at)
        session.last_record_at = max(session.last_record_at, copy.last_record_at)
        session.active_days.update(copy.active_days)
        if copy.has_interactive_record:
            session.has_interactive_record = True
        session.transcripts.extend(copy.transcripts)
    return session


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


def transcripts_of(project_folder: Path, session_id: str, problems: list[str]) -> tuple[list[Path], bool]:
    """The session's own transcript and its subagents' that are there, own first, and whether anything was passed over.

    What `list_files_at` passed over in the subagents folder (a folder it
    could not read, a symbolic link) is one of the problems, so a
    subagent's transcript is never left out without a word.
    """
    record_files: list[Path] = []
    own_transcript = project_folder / f"{session_id}.jsonl"
    if os.path.lexists(own_transcript):
        record_files.append(own_transcript)
    subagent_files, passed_over = list_files_at(project_folder, Path(session_id) / "subagents")
    for subagent_file in subagent_files:
        if subagent_file.suffix == ".jsonl":
            record_files.append(project_folder / subagent_file)
    for note in passed_over:
        # A note is "<path inside the project folder>: <why>".
        relative_path, _, reason = note.partition(": ")
        problems.append(f"Could not read {project_folder / relative_path} ({reason}).")
    return record_files, bool(passed_over)


def read_session(
    project_folder: Path, session_id: str, record_files: list[Path], selection: Selection, problems: list[str]
) -> FoundSession | None:
    """What the inventory keeps of one session, from its transcripts (transcripts_of).

    None when no transcript has a record inside the range.
    """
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
        # The session's own transcript, named even when only its subagents' are left.
        transcript=project_folder / f"{session_id}.jsonl",
        first_record_at=times.first_record_at,
        last_record_at=times.last_record_at,
        active_days=times.active_days,
        entrypoint=times.entrypoint,
        has_interactive_record=times.has_interactive_record,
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
    has_interactive_record: bool = False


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
            if claude_family.is_copied_from_another_session(record, session_id):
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
    if entrypoint in INTERACTIVE_ENTRYPOINTS:
        times.has_interactive_record = True


def threads_in_range(selection: Selection, problems: list[str]) -> tuple[list[FoundThread], int]:
    """Every Codex thread with a record inside the range, and how many more an unread compressed file may place there.

    A compressed file is unread when this Python has no `compression.zstd`
    or the file is cut short or damaged (read_thread).
    """
    found = codex_family.find_threads()
    problems.extend(found.problems)
    threads: list[FoundThread] = []
    unreadable_count = 0
    for agent_session in found.agent_sessions:
        compressed_files_not_read: list[Path] = []
        thread = read_thread(agent_session, selection, problems, compressed_files_not_read)
        if thread is not None:
            threads.append(thread)
        elif has_compressed_file_that_may_be_in_range(compressed_files_not_read, selection):
            unreadable_count += 1
    return threads, unreadable_count


def read_thread(
    agent_session: AgentSession, selection: Selection, problems: list[str], compressed_files_not_read: list[Path]
) -> FoundThread | None:
    """What the inventory keeps of one Codex thread; None when no rollout file read has a record inside the range.

    A compressed file is read only when this Python has `compression.zstd`.
    Each compressed file left unread, for want of it or because it is cut
    short or damaged, is added to `compressed_files_not_read`, so the
    caller can count the thread as unreadable.
    """
    zstd = codex_family.standard_library_zstd()
    # In the order they were listed, compressed or not, so that Codex
    # compressing a file never changes which one names the thread's folder.
    files_to_read = []
    for rollout in agent_session.files or ():
        rollout_file = agent_session.folder / rollout
        if rollout.name.endswith(codex_family.COMPRESSED_SUFFIX) and zstd is None:
            compressed_files_not_read.append(rollout_file)
        else:
            files_to_read.append(rollout_file)
    times = RecordTimes()
    for rollout_file in files_to_read:
        try:
            read_rollout_records(rollout_file, selection, times)
        except FileNotFoundError:
            # Codex moved the file (archived or compressed it) after the folder was listed.
            continue
        except codex_family.CannotDecompressRollout:
            # Cut short or damaged. The lines read before the damage are
            # whole records, and their times are kept.
            compressed_files_not_read.append(rollout_file)
        except OSError as error:
            problems.append(f"Could not read {rollout_file} ({type(error).__name__}).")
    if times.first_record_at is None or times.last_record_at is None:
        return None
    thread = FoundThread(
        id=agent_session.id,
        first_record_at=times.first_record_at,
        last_record_at=times.last_record_at,
        active_days=times.active_days,
        folder=agent_session.folder,
    )
    # Read from every file, whatever its age: the file that names the
    # folder may be older than the range, and a reverted thread's later
    # file may hold records and no `session_meta`.
    for rollout_file in files_to_read:
        thread.cwd = read_rollout_cwd(rollout_file)
        if thread.cwd is not None:
            break
    return thread


def read_rollout_records(rollout_file: Path, selection: Selection, times: RecordTimes) -> None:
    """Add to `times` each record in one rollout file whose own `timestamp` is inside the range.

    Raises OSError when the file cannot be read. A compressed file that is
    cut short or damaged raises codex_family.CannotDecompressRollout, a
    kind of OSError, after its lines before the damage are added. A file last changed before the range began is
    not opened, as for a Claude transcript (read_record_times).
    """
    if selection.started_at is not None and rollout_file.stat().st_mtime < selection.started_at.timestamp():
        return
    with rollout_lines(rollout_file) as lines:
        for line in lines:
            if b'"timestamp"' not in line:
                continue
            moment = time_under_key(line, "timestamp")
            if moment is not None and selection.holds(moment):
                add_record_time(times, moment, None)


def read_rollout_cwd(rollout_file: Path) -> Path | None:
    """The folder a thread worked in: the `cwd` in the payload of its rollout file's first `session_meta`.

    That one is the thread's own: a subagent's rollout carries its parent's
    second. None when the file names no absolute folder there, or cannot be
    read. Only each line's top-level `type` is looked at until that record.
    """
    try:
        with rollout_lines(rollout_file) as lines:
            for line in lines:
                if b'"session_meta"' not in line:
                    continue
                try:
                    record = json.loads(line)
                except (ValueError, RecursionError):
                    continue
                if isinstance(record, dict) and record.get("type") == "session_meta":
                    return cwd_of_session_meta(record)
    except OSError:
        return None
    return None


def rollout_lines(rollout_file: Path) -> contextlib.AbstractContextManager[Iterable[bytes]]:
    """One rollout file, opened to be read a line at a time: decompressed in memory when Codex compressed it.

    Called only for a compressed file when this Python has
    `compression.zstd` (read_thread). Raises OSError.
    """
    if rollout_file.name.endswith(codex_family.COMPRESSED_SUFFIX):
        return codex_family.compressed_rollout_lines(rollout_file)
    return rollout_file.open("rb")


def cwd_of_session_meta(record: dict[str, object]) -> Path | None:
    """The absolute folder a `session_meta` record's payload names as `cwd`; None for anything else."""
    payload = record.get("payload")
    if not isinstance(payload, dict):
        return None
    cwd = payload.get("cwd")
    if isinstance(cwd, str) and Path(cwd).is_absolute():
        return Path(cwd)
    return None


def has_compressed_file_that_may_be_in_range(compressed_files_not_read: list[Path], selection: Selection) -> bool:
    """True when one of a thread's compressed rollout files goodall did not read may hold a record inside the range.

    A file last changed before the range began holds nothing from it, as
    goodall.capture.codex_family.was_changed_since says for a work block.
    Any other regular file may, and goodall could not read it to tell; nor
    can it tell when the file's own time cannot be read.
    """
    for rollout_file in compressed_files_not_read:
        try:
            file_status = status_or_none(rollout_file)
        except OSError:
            return True
        if file_status is None or not stat.S_ISREG(file_status.st_mode):
            continue
        if selection.started_at is None or file_status.st_mtime >= selection.started_at.timestamp():
            return True
    return False


def conversations_in_range(selection: Selection, problems: list[str]) -> list[FoundConversation]:
    """Every Antigravity conversation with a step inside the range, in the order the family lists them."""
    found = antigravity_family.find_conversations()
    problems.extend(found.problems)
    conversations: list[FoundConversation] = []
    for agent_session in found.agent_sessions:
        conversation = read_conversation(agent_session, selection, problems)
        if conversation is not None:
            conversations.append(conversation)
    return conversations


def read_conversation(
    agent_session: AgentSession, selection: Selection, problems: list[str]
) -> FoundConversation | None:
    """What the inventory keeps of one Antigravity conversation; None when none of its steps is inside the range.

    A step may be in the whole transcript and in a chunk too; reading both
    changes nothing kept, since only times and days are. The chunks are
    read as one stream, because a step may be cut across two of them.
    """
    application_folder = agent_session.folder
    try:
        chunk_files = antigravity_family.chunk_files_of(application_folder, agent_session.id)
    except OSError as error:
        problems.append(
            f"Could not look inside {application_folder / 'brain' / agent_session.id} ({type(error).__name__})."
        )
        return None
    times = RecordTimes()
    whole_transcript = application_folder / antigravity_family.whole_transcript_of(agent_session.id)
    try:
        if changed_inside_range([whole_transcript], selection):
            with whole_transcript.open("rb") as lines:
                add_step_times(lines, selection, times)
    except FileNotFoundError:
        # A conversation with its database alone, or its steps in chunks alone.
        pass
    except OSError as error:
        problems.append(f"Could not read {whole_transcript} ({type(error).__name__}).")
    if chunk_files:
        chunk_paths = []
        for chunk_file in chunk_files:
            chunk_paths.append(application_folder / chunk_file)
        try:
            if changed_inside_range(chunk_paths, selection):
                add_step_times(read_joined_lines(chunk_paths), selection, times)
        except OSError as error:
            problems.append(f"Could not read {chunk_paths[0].parent} ({type(error).__name__}).")
    if times.first_record_at is None or times.last_record_at is None:
        return None
    return FoundConversation(
        id=agent_session.id,
        application_folder_name=application_folder.name,
        application_folder=application_folder,
        first_record_at=times.first_record_at,
        last_record_at=times.last_record_at,
        active_days=times.active_days,
    )


def changed_inside_range(record_files: list[Path], selection: Selection) -> bool:
    """True when any of these files was last changed at or after the range began, so it may hold a step inside it.

    A file last changed before the range began is not opened, as for a
    Claude transcript (read_record_times). Chunks are asked about together,
    since a step inside the range may begin in an earlier chunk. Raises
    OSError, FileNotFoundError among them, when a file cannot be looked at.
    """
    if selection.started_at is None:
        return True
    for record_file in record_files:
        if record_file.stat().st_mtime >= selection.started_at.timestamp():
            return True
    return False


def add_step_times(lines: Iterable[bytes], selection: Selection, times: RecordTimes) -> None:
    """Add to `times` each Antigravity step among `lines` whose `created_at` is inside the range.

    The lines are a whole transcript's, or its chunks' joined into one
    stream (read_joined_lines). Only `created_at` is read from a step. May
    raise OSError while the lines are read.
    """
    for line in lines:
        if b'"created_at"' not in line:
            continue
        moment = antigravity_family.record_time(line)
        if moment is not None and selection.holds(moment):
            add_record_time(times, moment, None)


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

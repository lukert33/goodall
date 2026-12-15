"""A preview report of the agent history on this Mac, read in place: what `goodall report` shows.

The backfill demo (Beads epic goodall-1wj) lets a person see what their
earlier work with Claude Code, Codex and Antigravity would give before any
eval copies it. This module chooses the Claude sessions, Codex threads and
Antigravity conversations, builds a preview timeline from them
(goodall.attribution.timeline_preview), and counts what it holds into four
sections, in the order the report shows them:

1. Coverage: the range asked and the range found, how many sessions,
   threads and conversations were found, how many the desktop app knows of
   whose transcript is gone, and which sources are not read at all.
2. By repository: for each repository, its Claude sessions (interactive or
   headless) and its Codex threads, the days with a record, and the hours
   with agent activity; then the Antigravity conversations, in one group
   of their own (see below).
3. Steer: the person's actions by provisional category, and the prompts
   split four ways by who sent them.
4. Oversight moments: each interruption, rejected tool call, answered
   question, plan approval and permission-mode change, with the file and
   line it came from.

Who calls it: goodall.analysis.report_command. The rules are written out in
docs/analysis/preview-report.md; change both together and raise
REPORT_RULES_VERSION.

Decisions a reader would otherwise reverse-engineer:

- Nothing in Claude Code's or Codex's folders is written or changed. The
  preview timeline is written to a temporary folder, which is removed
  before the report is returned: every pointer leads into the projects
  folder or a Codex folder, so nothing in the timeline file is needed
  afterwards.
- The report holds only counts, times, repository folders, and the file
  and line of each oversight moment. No text a person or a model wrote is
  read into it; the one look at a transcript beyond the timeline asks only
  whether three top-level keys are on a line (count_unusual_deliveries).
- The sessions and threads are chosen by goodall.capture.backfill_inventory,
  from the same flags `goodall backfill --dry-run` takes, so the two
  commands list the same sessions (Beads issue goodall-1wj.12). Sessions, their kinds,
  days and first and last records, and the sessions whose transcript is
  gone, are the inventory's counts; the preview timeline adds what only it
  can say: hours with agent activity, steer and oversight. Its entries are
  kept when they began inside the range, which is the inventory's rule for
  a record.
- A Claude session is known by its id alone (SessionKey), never by its
  project folder too: Claude Code sometimes keeps one session's
  transcript under two project folders, and the report counts it once.
  Every copy goes to the preview timeline, which keeps a line found in
  two copies once, by its session and uuid; a line with neither is
  counted from each copy, a limit docs/analysis/preview-report.md states.
- Hours with agent activity are when records were written, joined across
  gaps of up to 15 minutes. They are not how long anyone worked, and the
  report never says they are.
- There is no single share of the work for the person or the agents. Each
  line counts one kind of record.
- A Codex thread is counted on a line of its own in each repository, not
  split into interactive and headless as a Claude session is: the
  inventory reads no `originator` from a rollout, and Codex has no field
  like Claude's `entrypoint` (Beads issue goodall-1wj.14). Its prompts join
  the steer lines by the Codex actor label rules, and it gives no
  oversight moment, because no human action rules read Codex yet.
- A preview timeline reads one Codex folder. A thread kept in a second
  one (CODEX_HOME set, and `~/.codex` there too) is read in a timeline of
  its own, and the entries of both are counted together (preview_entries).
- Antigravity keeps no folder for a conversation, so its conversations
  are in no repository, and every one with a step inside the range is
  counted, whatever folders were asked for (goodall.capture.backfill_inventory,
  Beads issue goodall-r6f9). They are one group, with its conversations,
  days, hours with agent activity and the timeline's entries from them.
  Its steps join neither the steer lines nor the oversight moments: the
  preview timeline gives each step no actor, since no versioned rule
  decides who wrote one yet (goodall-fs9.36), and the report says so.
- The steer rules are expected to change after the authorship spike of
  8 December 2026, so they are kept together in `count_steer` and its
  tables.
"""

import json
import tempfile
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from goodall.analysis.desktop_session_markers import read_sessions_started_by_another
from goodall.attribution import timeline, timeline_preview
from goodall.attribution.human_activity import INTERRUPTION_MERGE_WINDOW_SECONDS, category_of
from goodall.attribution.timeline_entries import IN_CLAUDE_PROJECTS, IN_CODEX_HOME, SOURCE_ANTIGRAVITY, TimelineEntry
from goodall.capture import backfill_inventory, codex_family
from goodall.capture.backfill_inventory import ConversationHistory, RepositoryHistory, Selection, ThreadHistory
from goodall.core.runner import Runner

# The version of the rules in this module and in docs/analysis/preview-report.md.
# It moves when a counting rule changes, and says nothing about the JSON shape.
REPORT_RULES_VERSION = "7"

# The version of the shape of `goodall report --json`, written as `schema_version`
# in every document it writes, the failure document too. It moves only when a key
# goes away or changes meaning; adding a key does not move it. A reader such as
# an agent's skill checks this one, so a new counting rule does not break it.
REPORT_SCHEMA_VERSION = 1

# Records further apart than this are not joined into one stretch of agent activity.
ACTIVITY_GAP = timedelta(minutes=15)

# What the report does not read, by a fixed name each, in the order it lists them.
SOURCES_NOT_READ = {
    "claude_code_cloud_sessions": "Claude Code sessions run in the cloud",
    "cowork": "Cowork",
    "claude_chat": "Claude chats",
}

# The human action kinds that are a prompt the transcript marks as the person's.
PERSON_PROMPT_KINDS = ("typed_prompt", "relayed_prompt", "wrapped_prompt", "queued_prompt", "blocked_prompt")
# A prompt sent through the SDK: from a program, whoever wrote it.
PROGRAM_PROMPT_KINDS = ("sdk_prompt",)
# The actor label rules of a line another agent sent into the session or
# thread. A subagent's instructions from its own main agent are left out:
# they are the session talking to itself, not a sender from outside it.
AGENT_MESSAGE_RULES = ("another_agent_sent_message", "agent_started_side_session")
# The kinds of entry that stand for a whole transcript line, not a tool result or a piece of one.
WHOLE_LINE_KINDS = ("entry", "unfamiliar_entry")
# The top-level keys that mark a prompt marked as the person's as having
# come by an unusual path. Only whether a key is there is read.
UNUSUAL_DELIVERY_KEYS = ("sentAtMs", "queueSkipSlashCommands", "textNotTyped")

# The actor label rules of a line copied from another session or thread: a
# Claude fork's copy of its parent (docs/attribution/actor-label-rules.md,
# rule 0), and the parent's history Codex replays at the start of a
# subagent's rollout (Codex rule 11). Each is the parent's work, counted
# where the parent counts it.
COPIED_ENTRY_RULES = ("entry_copied_from_another_session", "codex_replayed_from_parent")

# The human action kinds shown as oversight moments, in the order the report lists them.
OVERSIGHT_KINDS = ("interruption", "tool_call_rejection", "question_answer", "plan_approval", "permission_mode_change")

# Interruption records in one session this close together are one act.
INTERRUPTION_MERGE_WINDOW = timedelta(seconds=INTERRUPTION_MERGE_WINDOW_SECONDS)

# The four lines of the steer section's prompts, by their key in --json.
TYPED_BY_THE_PERSON = "typed_in_sessions_the_person_started"
TYPED_IN_A_SESSION_ANOTHER_STARTED = "marked_typed_in_sessions_another_agent_or_the_app_started"
SENT_BY_ANOTHER = "sent_by_another_agent_or_a_program"
UNDECIDED = "undecided"


@dataclass(frozen=True)
class SessionKey:
    """A Claude session, by its id, as its transcript's path names it.

    The project folder is left out on purpose: Claude Code sometimes keeps
    one session's transcript under two project folders, and both copies
    are one session (Beads issue goodall-li7z).
    """

    session_id: str


@dataclass(frozen=True)
class ThreadKey:
    """A Codex thread, by its id, as its rollout files' names give it."""

    thread_id: str


@dataclass
class RepositorySummary:
    """One repository's line in the report. `repository` is None for the sessions goodall could not place."""

    repository: Path | None
    sessions: int = 0
    interactive_sessions: int = 0
    headless_sessions: int = 0
    other_sessions: int = 0
    codex_threads: int = 0
    active_days: int = 0
    seconds_with_agent_activity: float = 0.0
    first_record_at: datetime | None = None
    last_record_at: datetime | None = None
    sessions_known_to_be_gone: int = 0


@dataclass
class AntigravitySummary:
    """The Antigravity conversations' line in the report: one group, in no repository.

    `timeline_entries` is how many of the preview timeline's entries, one
    for each step, began inside the range.
    """

    conversations: int = 0
    active_days: int = 0
    seconds_with_agent_activity: float = 0.0
    timeline_entries: int = 0
    first_record_at: datetime | None = None
    last_record_at: datetime | None = None


@dataclass(frozen=True)
class OversightMoment:
    """One moment of oversight: its kind, when, and the transcript file and line it came from."""

    kind: str
    at: datetime
    file: Path
    line: int | None


@dataclass
class Steer:
    """The steer section: the person's actions by provisional category, and the prompts by who sent them."""

    actions_by_category: dict[str, int] = field(default_factory=dict)
    prompts: dict[str, int] = field(default_factory=dict)
    sessions_with_desktop_metadata: int = 0
    prompts_marked_human_with_unusual_delivery: int = 0


@dataclass
class PreviewReport:
    """Everything the report shows. `problems` are sentences naming files, never what is in them."""

    started_at: datetime | None
    ended_at: datetime
    first_record_at: datetime | None = None
    last_record_at: datetime | None = None
    sessions_found: int = 0
    sessions_known_to_be_gone: int = 0
    unattributed_sessions_left_out: int = 0
    codex_threads_found: int = 0
    codex_threads_unreadable: int = 0
    unattributed_codex_threads_left_out: int = 0
    goodall_started_sessions_left_out: int = 0
    goodall_started_codex_threads_left_out: int = 0
    antigravity_conversations_found: int = 0
    unmatched_folders: list[Path] = field(default_factory=list)
    repositories: list[RepositorySummary] = field(default_factory=list)
    antigravity: AntigravitySummary = field(default_factory=AntigravitySummary)
    steer: Steer = field(default_factory=Steer)
    oversight: list[OversightMoment] = field(default_factory=list)
    timeline_rules_version: str | None = None
    built: bool = True
    problems: list[str] = field(default_factory=list)


# The earliest moment a report reads from when the person names no start.
EARLIEST = datetime(1970, 1, 1, tzinfo=UTC)
# The latest moment a report reads to when the person names no end.
LATEST = datetime(9000, 1, 1, tzinfo=UTC)


def build_report(
    selection: Selection,
    include_unattributed: bool,
    runner: Runner,
    projects_folder: Path,
    desktop_folder: Path,
    now: datetime,
    goodall_started: Collection[tuple[str, str]] = frozenset(),
) -> PreviewReport:
    """Choose the sessions and threads, build their preview timeline in a temporary folder, and count it into a report.

    `selection` comes from goodall.capture.backfill_command.selection_from_flags,
    and `include_unattributed` adds the sessions and threads goodall could
    not place in a repository, as `--include-unattributed` does for the
    backfill. An open end of the range reads to the first record there is,
    or to `now`. `goodall_started` names the agent sessions goodall started
    itself, as (app family, agent session id), which the inventory leaves
    out (goodall.capture.backfill_command.goodall_started_from_settings
    reads them). When the preview timeline cannot be built, `built` is
    false and `problems` says why. Git is asked only through `runner`.
    """
    range_start = selection.started_at if selection.started_at is not None else EARLIEST
    if selection.ended_before is None:
        # The inventory has no upper end then, so neither does the timeline: a
        # session still writing as the report runs is counted whole by both.
        range_end = LATEST
        report = PreviewReport(started_at=selection.started_at, ended_at=now)
    else:
        # The timeline counts the whole of its last second; the inventory's range ends just before `ended_before`.
        range_end = selection.ended_before - timedelta(seconds=1)
        report = PreviewReport(started_at=selection.started_at, ended_at=range_end)
    inventory = backfill_inventory.find_history(selection, runner, projects_folder, desktop_folder, goodall_started)
    report.problems.extend(inventory.problems)
    report.goodall_started_sessions_left_out = inventory.goodall_started_session_count
    report.goodall_started_codex_threads_left_out = inventory.codex_goodall_started_thread_count
    report.unmatched_folders = list(inventory.unmatched_folders)
    report.codex_threads_unreadable = inventory.codex_unreadable_thread_count
    if not include_unattributed:
        report.unattributed_sessions_left_out = len(inventory.unattributed.sessions)
        report.unattributed_codex_threads_left_out = len(inventory.codex_unattributed.threads)

    histories = inventory.listed_histories(include_unattributed)
    thread_histories = inventory.listed_thread_histories(include_unattributed)
    repository_of_key: dict[SessionKey | ThreadKey, Path | None] = {}
    chosen_files = []
    for history in histories:
        for found_session in history.sessions:
            # A session Claude Code keeps in more than one project folder has
            # a transcript in each; the timeline counts an entry kept in both once.
            for transcript in found_session.transcripts:
                repository_of_key[key_of_transcript(projects_folder, transcript)] = history.repository
                chosen_files.append(transcript)
    threads_by_folder: dict[Path, list[str]] = {}
    for thread_history in thread_histories:
        for thread in thread_history.threads:
            repository_of_key[ThreadKey(thread.id)] = thread_history.repository
            if thread.folder is not None:
                threads_by_folder.setdefault(thread.folder, []).append(thread.id)
    # Every Antigravity conversation in range, whatever the folders asked: it keeps no folder to choose it by.
    report.antigravity_conversations_found = len(inventory.antigravity.conversations)
    gemini_folder = None
    conversations_chosen = []
    for conversation in inventory.antigravity.conversations:
        gemini_folder = conversation.application_folder.parent
        conversations_chosen.append((conversation.application_folder_name, conversation.id))

    entries: list[TimelineEntry] = []
    if chosen_files or threads_by_folder or conversations_chosen:
        built_entries = preview_entries(
            projects_folder,
            chosen_files,
            threads_by_folder,
            range_start,
            range_end,
            now,
            report,
            gemini_folder,
            conversations_chosen,
        )
        if built_entries is None:
            report.built = False
            return report
        entries = built_entries

    entries_by_key: dict[SessionKey | ThreadKey, list[TimelineEntry]] = {}
    for key in repository_of_key:
        entries_by_key[key] = []
    antigravity_entries = []
    for entry in entries:
        # An Antigravity step belongs to no session, thread or repository, and
        # has no actor, so it is counted on its own line and nowhere else.
        if entry.source == SOURCE_ANTIGRAVITY:
            if selection.holds(entry.started_at):
                antigravity_entries.append(entry)
            continue
        # A fork's transcript begins with copies of its parent's lines, at
        # the parent's times, and a Codex subagent's rollout with a replay
        # of its parent's history, stamped when it was forked. The parent
        # counts them, and the inventory passes a fork's copies over.
        if entry.label_rule in COPIED_ENTRY_RULES:
            continue
        # An entry that began before the range and runs into it is not a record inside it.
        if not selection.holds(entry.started_at):
            continue
        entry_key = key_of_entry(entry)
        if entry_key is not None and entry_key in entries_by_key:
            entries_by_key[entry_key].append(entry)

    claude_history_of: dict[Path | None, RepositoryHistory] = {}
    for history in histories:
        claude_history_of[history.repository] = history
    codex_history_of: dict[Path | None, ThreadHistory] = {}
    for thread_history in thread_histories:
        codex_history_of[thread_history.repository] = thread_history
    for repository in repositories_in_order([*claude_history_of, *codex_history_of]):
        repository_entries = []
        for key, key_entries in entries_by_key.items():
            if repository_of_key[key] == repository:
                repository_entries.extend(key_entries)
        summary = summary_of(
            repository, claude_history_of.get(repository), codex_history_of.get(repository), repository_entries
        )
        report.repositories.append(summary)
        report.sessions_found += summary.sessions
        report.codex_threads_found += summary.codex_threads
        report.sessions_known_to_be_gone += summary.sessions_known_to_be_gone
        for record_at in (summary.first_record_at, summary.last_record_at):
            if record_at is None:
                continue
            if report.first_record_at is None or record_at < report.first_record_at:
                report.first_record_at = record_at
            if report.last_record_at is None or record_at > report.last_record_at:
                report.last_record_at = record_at
    report.antigravity = antigravity_summary_of(inventory.antigravity, antigravity_entries)
    for record_at in (report.antigravity.first_record_at, report.antigravity.last_record_at):
        if record_at is None:
            continue
        if report.first_record_at is None or record_at < report.first_record_at:
            report.first_record_at = record_at
        if report.last_record_at is None or record_at > report.last_record_at:
            report.last_record_at = record_at

    started_by_another = read_sessions_started_by_another(desktop_folder, report.problems)
    report.steer = count_steer(projects_folder, entries_by_key, started_by_another)
    in_own_sessions = []
    for key_entries in entries_by_key.values():
        in_own_sessions.extend(key_entries)
    report.oversight = oversight_moments(projects_folder, in_own_sessions)
    interruptions = 0
    for moment in report.oversight:
        if moment.kind == "interruption":
            interruptions += 1
    if interruptions:
        report.steer.actions_by_category[category_of("interruption")] = interruptions
    return report


def preview_entries(
    projects_folder: Path,
    session_files: list[Path],
    threads_by_folder: dict[Path, list[str]],
    range_start: datetime,
    range_end: datetime,
    now: datetime,
    report: PreviewReport,
    gemini_folder: Path | None = None,
    antigravity_conversations: Sequence[tuple[str, str]] = (),
) -> list[TimelineEntry] | None:
    """The preview timeline's entries for the chosen sessions, threads and conversations; None when not built.

    build_preview_timeline reads one Codex folder, so each Codex folder that
    holds a chosen thread gets a timeline of its own, and the Claude
    sessions and Antigravity conversations are read with the first. Each is built in a temporary folder
    that is removed before this returns. A later build's problems name its
    Codex folder, and one it repeats word for word (about the projects
    folder, which every build lists) is added once.
    """
    codex_folders: list[Path | None] = [*threads_by_folder]
    if not codex_folders:
        codex_folders.append(None)
    entries: list[TimelineEntry] = []
    with tempfile.TemporaryDirectory(prefix="goodall-preview-") as temporary_folder:
        for place, codex_folder in enumerate(codex_folders):
            claude_files = session_files if place == 0 else []
            codex_threads = threads_by_folder[codex_folder] if codex_folder is not None else None
            # Only the first build reads Antigravity, so no step is counted twice.
            folder_for_antigravity = gemini_folder if place == 0 and antigravity_conversations else None
            output_folder = Path(temporary_folder) / str(place)
            output_folder.mkdir()
            build = timeline_preview.build_preview_timeline(
                projects_folder,
                claude_files,
                range_start,
                range_end,
                output_folder,
                now,
                codex_folder=codex_folder,
                codex_threads=codex_threads,
                gemini_folder=folder_for_antigravity,
                antigravity_conversations=antigravity_conversations,
            )
            for problem in build.problems:
                if problem in report.problems:
                    continue
                if place > 0:
                    # Codex's problems say "Codex's own folder" without naming it.
                    problem = f"In the Codex folder {codex_folder}: {problem}"
                report.problems.append(problem)
            if not build.built:
                return None
            entries.extend(timeline.read_entries_overlapping(build.timeline_file, range_start, range_end))
            report.timeline_rules_version = timeline.read_metadata(build.timeline_file).get("rules_version")
    return entries


def repositories_in_order(repositories: Sequence[Path | None]) -> list[Path | None]:
    """Each repository once, by its path, with None (the unattributed group) last, as the inventory lists them."""
    named = set()
    has_unattributed = False
    for repository in repositories:
        if repository is None:
            has_unattributed = True
        else:
            named.add(repository)
    ordered: list[Path | None] = [*sorted(named)]
    if has_unattributed:
        ordered.append(None)
    return ordered


def key_of_transcript(projects_folder: Path, transcript: Path) -> SessionKey:
    """The session a session's own transcript, `<project>/<session id>.jsonl`, belongs to."""
    relative = transcript.relative_to(projects_folder)
    return SessionKey(relative.parts[1].removesuffix(".jsonl"))


def key_of_entry(entry: TimelineEntry) -> SessionKey | ThreadKey | None:
    """The session or thread an entry belongs to; None for a rollout file whose name names no thread.

    A Claude subagent's transcript is under `<project>/<session id>/subagents/`.
    A Codex thread is named at the end of its rollout file's name.
    """
    if entry.raw_record.kept_in == IN_CODEX_HOME:
        thread_id = codex_family.thread_of_rollout(Path(entry.raw_record.path.name))
        if thread_id is None:
            return None
        return ThreadKey(thread_id)
    parts = entry.raw_record.path.parts
    return SessionKey(parts[1].removesuffix(".jsonl"))


def summary_of(
    repository: Path | None,
    history: RepositoryHistory | None,
    thread_history: ThreadHistory | None,
    repository_entries: list[TimelineEntry],
) -> RepositorySummary:
    """One repository's line: the inventory's counts of its sessions and threads, and the hours its entries give."""
    moments = []
    for entry in repository_entries:
        moments.append(entry.started_at)
    summary = RepositorySummary(repository=repository, seconds_with_agent_activity=seconds_with_activity(moments))
    days = set()
    record_moments = []
    if history is not None:
        summary.sessions = len(history.sessions)
        summary.interactive_sessions = history.interactive_session_count()
        summary.headless_sessions = history.headless_session_count()
        summary.other_sessions = history.other_session_count()
        summary.sessions_known_to_be_gone = len(history.gone_sessions)
        days.update(history.active_days())
        record_moments.extend([history.first_record_at(), history.last_record_at()])
    if thread_history is not None:
        summary.codex_threads = len(thread_history.threads)
        days.update(thread_history.active_days())
        record_moments.extend([thread_history.first_record_at(), thread_history.last_record_at()])
    summary.active_days = len(days)
    known_moments = []
    for moment in record_moments:
        if moment is not None:
            known_moments.append(moment)
    summary.first_record_at = min(known_moments, default=None)
    summary.last_record_at = max(known_moments, default=None)
    return summary


def antigravity_summary_of(
    history: ConversationHistory, antigravity_entries: list[TimelineEntry]
) -> AntigravitySummary:
    """The Antigravity line: the inventory's counts of its conversations, and the hours and entries its steps give."""
    moments = []
    for entry in antigravity_entries:
        moments.append(entry.started_at)
    return AntigravitySummary(
        conversations=len(history.conversations),
        active_days=len(history.active_days()),
        seconds_with_agent_activity=seconds_with_activity(moments),
        timeline_entries=len(antigravity_entries),
        first_record_at=history.first_record_at(),
        last_record_at=history.last_record_at(),
    )


def seconds_with_activity(moments: Sequence[datetime]) -> float:
    """The union of the stretches between records no more than ACTIVITY_GAP apart, in seconds.

    A record alone, with no other within the gap on either side, adds
    nothing: one moment is not a stretch of time.
    """
    ordered = sorted(moments)
    total = 0.0
    for earlier, later in zip(ordered, ordered[1:], strict=False):
        gap = later - earlier
        if gap <= ACTIVITY_GAP:
            total += gap.total_seconds()
    return total


def count_steer(
    projects_folder: Path,
    entries_by_key: dict[SessionKey | ThreadKey, list[TimelineEntry]],
    started_by_another: dict[str, bool],
) -> Steer:
    """The steer section: the person's actions by category, and each prompt on one of four lines.

    1. Typed in a session the person started: a prompt the transcript marks
       as the person's, in a session no desktop file marks as started by
       another (a session with no file counts here, and so does every Codex
       thread: the desktop app keeps no file about one).
    2. Marked as typed, in a session another agent or the app started.
    3. Sent by another agent or a program: a Claude SDK prompt, or a line
       whose actor label rule says another agent sent it.
    4. Undecided: a Claude user line no rule could give an actor, or a
       Codex prompt with no actor outside a thread an agent started.
    Messages between the agents of one Codex run (`codex_agent_message`)
    are not counted, as a Claude subagent's instructions are not.
    """
    steer = Steer(
        prompts={TYPED_BY_THE_PERSON: 0, TYPED_IN_A_SESSION_ANOTHER_STARTED: 0, SENT_BY_ANOTHER: 0, UNDECIDED: 0}
    )
    person_prompt_lines: dict[Path, list[int]] = {}
    for key, session_entries in entries_by_key.items():
        session_started_by_another = False
        if isinstance(key, SessionKey):
            if key.session_id in started_by_another:
                steer.sessions_with_desktop_metadata += 1
            session_started_by_another = started_by_another.get(key.session_id, False)
        counted_lines = set()
        for entry in session_entries:
            # Interruptions are counted from the oversight moments, where
            # the records of one act are merged (build_report).
            if entry.actor == "human" and entry.category is not None and entry.kind != "interruption":
                steer.actions_by_category[entry.category] = steer.actions_by_category.get(entry.category, 0) + 1
            line = (entry.raw_record.path, entry.position)
            if entry.kind in PERSON_PROMPT_KINDS:
                if session_started_by_another:
                    steer.prompts[TYPED_IN_A_SESSION_ANOTHER_STARTED] += 1
                else:
                    steer.prompts[TYPED_BY_THE_PERSON] += 1
                # The unusual delivery keys are Claude Code's; a rollout has none.
                if isinstance(key, SessionKey) and entry.position is not None:
                    person_prompt_lines.setdefault(Path(entry.raw_record.path), []).append(entry.position)
            elif isinstance(key, ThreadKey) and entry.kind in PROGRAM_PROMPT_KINDS:
                # A Codex prompt with no actor: in a thread an agent started
                # it is the run talking to itself, as a Claude subagent's
                # instructions are, and is not counted; anywhere else Codex
                # does not say who sent it (`codex exec` takes a person's
                # prompt too, and an originator goodall has not met may be
                # a person's), so its sender is undecided.
                if not entry.in_subagent:
                    steer.prompts[UNDECIDED] += 1
            elif entry.kind in PROGRAM_PROMPT_KINDS:
                steer.prompts[SENT_BY_ANOTHER] += 1
            elif entry.label_rule in AGENT_MESSAGE_RULES and line not in counted_lines:
                counted_lines.add(line)
                steer.prompts[SENT_BY_ANOTHER] += 1
            elif (
                entry.kind in WHOLE_LINE_KINDS
                and entry.line_type == "user"
                and entry.actor is None
                and line not in counted_lines
            ):
                counted_lines.add(line)
                steer.prompts[UNDECIDED] += 1
    steer.prompts_marked_human_with_unusual_delivery = count_unusual_deliveries(projects_folder, person_prompt_lines)
    return steer


def count_unusual_deliveries(projects_folder: Path, lines_by_file: dict[Path, list[int]]) -> int:
    """How many of the given transcript lines have one of UNUSUAL_DELIVERY_KEYS at their top level.

    `lines_by_file` holds line numbers, counting from 1, for each
    transcript's path inside `projects_folder`. Only whether a key is
    there is read; a file that cannot be read adds nothing.
    """
    count = 0
    for relative_path, line_numbers in lines_by_file.items():
        wanted = set(line_numbers)
        try:
            with (projects_folder / relative_path).open(encoding="utf-8", errors="replace") as lines:
                for line_number, line in enumerate(lines, start=1):
                    if line_number not in wanted:
                        continue
                    try:
                        record = json.loads(line)
                    except (ValueError, RecursionError):
                        continue
                    if not isinstance(record, dict):
                        continue
                    for key in UNUSUAL_DELIVERY_KEYS:
                        if key in record:
                            count += 1
                            break
        except OSError:
            continue
    return count


def oversight_moments(projects_folder: Path, entries: Sequence[TimelineEntry]) -> list[OversightMoment]:
    """Every oversight moment, oldest first, each pointing at its transcript file and line.

    Interruption records of one session no more than
    INTERRUPTION_MERGE_WINDOW apart are one moment, pointing at the first.
    Only Claude Code's transcripts give one: no human action rules read
    Codex's rollout files yet.
    """
    ordered = sorted(entries, key=lambda entry: entry.started_at)
    moments: list[OversightMoment] = []
    last_interruption_of_session: dict[SessionKey | ThreadKey | None, datetime] = {}
    for entry in ordered:
        if entry.kind not in OVERSIGHT_KINDS or entry.raw_record.kept_in != IN_CLAUDE_PROJECTS:
            continue
        if entry.kind == "interruption":
            # One press of Escape can write two records a moment apart; they
            # are one act, as goodall.attribution.human_activity counts them.
            session = key_of_entry(entry)
            earlier = last_interruption_of_session.get(session)
            last_interruption_of_session[session] = entry.started_at
            if earlier is not None and entry.started_at - earlier <= INTERRUPTION_MERGE_WINDOW:
                continue
        moments.append(
            OversightMoment(entry.kind, entry.started_at, projects_folder / entry.raw_record.path, entry.position)
        )
    moments.sort(key=lambda moment: (moment.at, OVERSIGHT_KINDS.index(moment.kind)))
    return moments


def format_moment(moment: datetime | None) -> str | None:
    """A moment for --json: UTC to the second, ending in Z; None stays None."""
    if moment is None:
        return None
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def repository_as_json(summary: RepositorySummary) -> dict[str, object]:
    return {
        "repository": str(summary.repository) if summary.repository is not None else None,
        "sessions": summary.sessions,
        "interactive_sessions": summary.interactive_sessions,
        "headless_sessions": summary.headless_sessions,
        "other_sessions": summary.other_sessions,
        "codex_threads": summary.codex_threads,
        "active_days": summary.active_days,
        "hours_with_agent_activity": round(summary.seconds_with_agent_activity / 3600, 2),
        "first_record_at": format_moment(summary.first_record_at),
        "last_record_at": format_moment(summary.last_record_at),
        "sessions_known_to_be_gone": summary.sessions_known_to_be_gone,
    }


def antigravity_as_json(summary: AntigravitySummary) -> dict[str, object]:
    return {
        "conversations": summary.conversations,
        "active_days": summary.active_days,
        "hours_with_agent_activity": round(summary.seconds_with_agent_activity / 3600, 2),
        "timeline_entries": summary.timeline_entries,
        "first_record_at": format_moment(summary.first_record_at),
        "last_record_at": format_moment(summary.last_record_at),
    }


def report_as_json(report: PreviewReport, since: str | None, until: str | None) -> dict[str, object]:
    """The report as one JSON document, in the stable shape docs/analysis/preview-report.md gives."""
    repositories = []
    for summary in report.repositories:
        repositories.append(repository_as_json(summary))
    oversight = []
    for moment in report.oversight:
        oversight.append(
            {"kind": moment.kind, "at": format_moment(moment.at), "file": str(moment.file), "line": moment.line}
        )
    return {
        "preview": True,
        "schema_version": REPORT_SCHEMA_VERSION,
        "report_rules_version": REPORT_RULES_VERSION,
        "timeline_rules_version": report.timeline_rules_version,
        "coverage": {
            "range_asked": {
                "since": since,
                "until": until,
                "started_at": format_moment(report.started_at),
                "ended_at": format_moment(report.ended_at),
            },
            "range_found": {
                "first_record_at": format_moment(report.first_record_at),
                "last_record_at": format_moment(report.last_record_at),
            },
            "sessions_found": report.sessions_found,
            "sessions_known_to_be_gone": report.sessions_known_to_be_gone,
            "unattributed_sessions_left_out": report.unattributed_sessions_left_out,
            "codex_threads_found": report.codex_threads_found,
            "codex_threads_unreadable": report.codex_threads_unreadable,
            "unattributed_codex_threads_left_out": report.unattributed_codex_threads_left_out,
            "goodall_started_sessions_left_out": report.goodall_started_sessions_left_out,
            "goodall_started_codex_threads_left_out": report.goodall_started_codex_threads_left_out,
            "antigravity_conversations_found": report.antigravity_conversations_found,
            "unmatched_folders": [str(folder) for folder in report.unmatched_folders],
            "sources_not_read": list(SOURCES_NOT_READ),
        },
        "repositories": repositories,
        "antigravity": antigravity_as_json(report.antigravity),
        "steer": {
            "actions_by_category": report.steer.actions_by_category,
            "prompts": report.steer.prompts,
            "sessions_with_desktop_metadata": report.steer.sessions_with_desktop_metadata,
            "prompts_marked_human_with_unusual_delivery": report.steer.prompts_marked_human_with_unusual_delivery,
        },
        "oversight": oversight,
        "problems": report.problems,
    }

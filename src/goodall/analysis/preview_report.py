"""A preview report of the Claude Code history on this Mac, read in place: what `goodall report` shows.

The backfill demo (Beads epic goodall-1wj) lets a person see what their
earlier work with Claude Code would give before any eval copies it. This
module chooses the sessions, builds a preview timeline from them
(goodall.attribution.timeline_preview), and counts what it holds into four
sections, in the order the report shows them:

1. Coverage: the range asked and the range found, how many sessions were
   found, how many the desktop app knows of whose transcript is gone, and
   which sources are not read at all.
2. By repository: for each repository, its sessions (interactive or
   headless), the days with a record, and the hours with agent activity.
3. Steer: the person's actions by provisional category, and the prompts
   split four ways by who sent them.
4. Oversight moments: each interruption, rejected tool call, answered
   question, plan approval and permission-mode change, with the file and
   line it came from.

Who calls it: goodall.analysis.report_command. The rules are written out in
docs/analysis/preview-report.md; change both together and raise
REPORT_RULES_VERSION.

Decisions a reader would otherwise reverse-engineer:

- Nothing in Claude Code's folders is written or changed. The preview
  timeline is written to a temporary folder, which is removed before the
  report is returned: every pointer leads into the projects folder, so
  nothing in the timeline file is needed afterwards.
- The report holds only counts, times, repository folders, and the file
  and line of each oversight moment. No text a person or a model wrote is
  read into it; the one look at a transcript beyond the timeline asks only
  whether three top-level keys are on a line (count_unusual_deliveries).
- A session is chosen by the repository it worked in
  (goodall.capture.session_repositories), and is in range when any of its
  timeline entries is, by the preview timeline's own rule.
- Hours with agent activity are when records were written, joined across
  gaps of up to 15 minutes. They are not how long anyone worked, and the
  report never says they are.
- There is no single share of the work for the person or the agents. Each
  line counts one kind of record.
- The steer rules are expected to change after the authorship spike of
  8 December 2026, so they are kept together in `count_steer` and its
  tables.
"""

import json
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from goodall.analysis.desktop_sessions import DesktopSession, read_desktop_sessions
from goodall.attribution import timeline, timeline_preview
from goodall.attribution.human_activity import INTERRUPTION_MERGE_WINDOW_SECONDS, category_of
from goodall.attribution.timeline_entries import TimelineEntry
from goodall.capture import claude_family
from goodall.capture.session_repositories import RepositoryAnswer, RepositoryFinder, repositories_of_sessions
from goodall.core.runner import Runner

# The version of the rules in this module and in docs/analysis/preview-report.md.
REPORT_RULES_VERSION = "1"

# Records further apart than this are not joined into one stretch of agent activity.
ACTIVITY_GAP = timedelta(minutes=15)

# What the report does not read, by a fixed name each, in the order it lists them.
SOURCES_NOT_READ = {
    "claude_code_cloud_sessions": "Claude Code sessions run in the cloud",
    "cowork": "Cowork",
    "claude_chat": "Claude chats",
    "codex": "Codex",
    "antigravity": "Antigravity",
}

# How a session is counted, by the source application its records name.
INTERACTIVE_APPLICATIONS = ("claude_code_terminal", "claude_desktop_code_tab")
HEADLESS_APPLICATIONS = ("claude_code_sdk",)

# The human action kinds that are a prompt the transcript marks as the person's.
PERSON_PROMPT_KINDS = ("typed_prompt", "relayed_prompt", "wrapped_prompt", "queued_prompt", "blocked_prompt")
# A prompt sent through the SDK: from a program, whoever wrote it.
PROGRAM_PROMPT_KINDS = ("sdk_prompt",)
# The actor label rules of a line another agent sent into the session. A
# subagent's instructions from its own main agent are left out: they are
# the session talking to itself, not a sender from outside it.
AGENT_MESSAGE_RULES = ("another_agent_sent_message", "agent_started_side_session")
# The kinds of entry that stand for a whole transcript line, not a tool result or a piece of one.
WHOLE_LINE_KINDS = ("entry", "unfamiliar_entry")
# The top-level keys that mark a prompt marked as the person's as having
# come by an unusual path. Only whether a key is there is read.
UNUSUAL_DELIVERY_KEYS = ("sentAtMs", "queueSkipSlashCommands", "textNotTyped")

# The actor label rule of a line a fork copied from its parent (docs/attribution/actor-label-rules.md, rule 0).
COPIED_ENTRY_RULE = "entry_copied_from_another_session"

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
class Selection:
    """Which sessions the person asked for, by the flags `goodall backfill --dry-run` also takes.

    - `repositories`: only the repositories that are these folders or
      inside them, when any are given, as resolved folders.
    - `excluded_folders`: never a session whose repository or folder is inside one.
    - `include_unattributed`: also the sessions goodall cannot place in a repository.
    """

    repositories: Sequence[Path] = ()
    excluded_folders: Sequence[Path] = ()
    include_unattributed: bool = False


@dataclass(frozen=True)
class SessionKey:
    """A Claude session, by its project folder's name and its id, as its transcript's path names them."""

    project: str
    session_id: str


@dataclass
class RepositorySummary:
    """One repository's line in the report. `repository` is None for the sessions goodall could not place."""

    repository: Path | None
    sessions: int = 0
    interactive_sessions: int = 0
    headless_sessions: int = 0
    other_sessions: int = 0
    active_days: int = 0
    seconds_with_agent_activity: float = 0.0
    first_record_at: datetime | None = None
    last_record_at: datetime | None = None
    sessions_known_to_be_gone: int = 0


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
    repositories: list[RepositorySummary] = field(default_factory=list)
    steer: Steer = field(default_factory=Steer)
    oversight: list[OversightMoment] = field(default_factory=list)
    timeline_rules_version: str | None = None
    built: bool = True
    problems: list[str] = field(default_factory=list)


# The earliest moment a report reads from when the person names no start.
EARLIEST = datetime(1970, 1, 1, tzinfo=UTC)


def build_report(
    projects_folder: Path,
    desktop_folder: Path,
    runner: Runner,
    selection: Selection,
    started_at: datetime | None,
    ended_at: datetime,
    now: datetime,
) -> PreviewReport:
    """Choose the sessions, build their preview timeline in a temporary folder, and count it into a report.

    `started_at` None reads from the first record there is. When the
    preview timeline cannot be built, `built` is false and `problems` says
    why. Git is asked only through `runner`.
    """
    report = PreviewReport(started_at=started_at, ended_at=ended_at)
    transcripts = session_transcripts(projects_folder, report.problems)
    desktop_sessions = read_desktop_sessions(desktop_folder, report.problems)
    finder = RepositoryFinder(runner, given_folders=list(selection.repositories))
    selection = with_repositories_of_given_folders(finder, selection)
    answers = repositories_of_sessions(finder, transcripts)

    repository_of_session: dict[SessionKey, Path | None] = {}
    chosen_files = []
    for transcript, answer in answers.items():
        if not is_chosen(answer, selection):
            continue
        if started_at is not None and not may_hold_records_since(transcript, started_at):
            continue
        repository_of_session[key_of_transcript(projects_folder, transcript)] = answer.repository
        chosen_files.append(transcript)

    entries: list[TimelineEntry] = []
    range_start = started_at if started_at is not None else EARLIEST
    if chosen_files:
        with tempfile.TemporaryDirectory(prefix="goodall-preview-") as temporary_folder:
            build = timeline_preview.build_preview_timeline(
                projects_folder, chosen_files, range_start, ended_at, Path(temporary_folder), now
            )
            report.problems.extend(build.problems)
            if not build.built:
                report.built = False
                return report
            entries = timeline.read_entries_overlapping(build.timeline_file, range_start, ended_at)
            report.timeline_rules_version = timeline.read_metadata(build.timeline_file).get("rules_version")

    entries_by_session: dict[SessionKey, list[TimelineEntry]] = {}
    for entry in entries:
        # A fork's transcript begins with copies of its parent's lines, at
        # the parent's times; they would make the fork found in a range
        # before it existed. The parent's own transcript counts them.
        if entry.label_rule == COPIED_ENTRY_RULE:
            continue
        entries_by_session.setdefault(key_of_entry(entry), []).append(entry)

    summaries: dict[Path | None, RepositorySummary] = {}
    for session, session_entries in entries_by_session.items():
        repository = repository_of_session.get(session)
        if repository not in summaries:
            summaries[repository] = RepositorySummary(repository)
        add_session(summaries[repository], session_entries)
    for repository, summary in summaries.items():
        repository_entries = []
        for session, session_entries in entries_by_session.items():
            if repository_of_session.get(session) == repository:
                repository_entries.extend(session_entries)
        add_activity(summary, repository_entries)

    known_sessions = set()
    for session in key_of_every_transcript(projects_folder, transcripts):
        known_sessions.add(session.session_id)
    gone_by_repository = count_gone_sessions(desktop_sessions, known_sessions, finder, selection, range_start, ended_at)
    for repository, gone in gone_by_repository.items():
        if repository not in summaries:
            summaries[repository] = RepositorySummary(repository)
        summaries[repository].sessions_known_to_be_gone = gone
        report.sessions_known_to_be_gone += gone

    report.repositories = sorted(summaries.values(), key=repository_order)
    report.sessions_found = len(entries_by_session)
    for session_entries in entries_by_session.values():
        for entry in session_entries:
            if report.first_record_at is None or entry.started_at < report.first_record_at:
                report.first_record_at = entry.started_at
            if report.last_record_at is None or entry.started_at > report.last_record_at:
                report.last_record_at = entry.started_at
    report.steer = count_steer(projects_folder, entries_by_session, desktop_sessions)
    in_own_sessions = []
    for session_entries in entries_by_session.values():
        in_own_sessions.extend(session_entries)
    report.oversight = oversight_moments(projects_folder, in_own_sessions)
    interruptions = 0
    for moment in report.oversight:
        if moment.kind == "interruption":
            interruptions += 1
    if interruptions:
        report.steer.actions_by_category[category_of("interruption")] = interruptions
    return report


def session_transcripts(projects_folder: Path, problems: list[str]) -> list[Path]:
    """Every Claude session's own transcript in the projects folder, `<project>/<session id>.jsonl`, sorted."""
    transcripts: list[Path] = []
    if not projects_folder.is_dir():
        problems.append(f"Claude Code's projects folder {projects_folder} is not there, so no session was read.")
        return transcripts
    for project_folder in sorted(projects_folder.iterdir()):
        if not project_folder.is_dir():
            continue
        try:
            session_ids = claude_family.list_claude_sessions(project_folder)
        except OSError:
            problems.append(f"The project folder {project_folder} could not be read.")
            continue
        for session_id in session_ids:
            transcript = project_folder / f"{session_id}.jsonl"
            if transcript.is_file():
                transcripts.append(transcript)
    return transcripts


def with_repositories_of_given_folders(finder: RepositoryFinder, selection: Selection) -> Selection:
    """The selection with each `--repo` folder that git places in a repository replaced by that repository.

    So a worktree, or a folder inside a checkout, stands for its repository.
    A folder git places in none, or that is gone, is kept as given: it may
    hold several repositories, or stand for one by its path.
    """
    if not selection.repositories:
        return selection
    answers = finder.find(list(selection.repositories))
    repositories = []
    for given_folder in selection.repositories:
        repository = answers[given_folder].repository
        repositories.append(repository if repository is not None else given_folder)
    return Selection(repositories, selection.excluded_folders, selection.include_unattributed)


def may_hold_records_since(transcript: Path, started_at: datetime) -> bool:
    """False when a session's transcript and its subagents' were all last changed before `started_at`.

    Claude Code appends to a transcript as it writes, so a file last changed
    before the range holds no record in it, and reading it would only cost
    time: a person's whole history can take a minute to read. A file whose
    time cannot be read is kept, to be read and reported by the timeline.
    """
    files = [transcript]
    subagents_folder = transcript.with_suffix("") / "subagents"
    if subagents_folder.is_dir():
        files.extend(subagents_folder.rglob("*.jsonl"))
    for record_file in files:
        try:
            changed_at = datetime.fromtimestamp(record_file.stat().st_mtime, tz=UTC)
        except OSError:
            return True
        if changed_at >= started_at:
            return True
    return False


def is_inside(path: Path, folder: Path) -> bool:
    """True when `path` is `folder` or inside it, comparing whole folder names."""
    return path == folder or folder in path.parents


def is_chosen(answer: RepositoryAnswer, selection: Selection) -> bool:
    """True when a session placed by `answer` is one the person asked for."""
    for excluded_folder in selection.excluded_folders:
        if answer.repository is not None and is_inside(answer.repository, excluded_folder):
            return False
        if answer.cwd is not None and is_inside(answer.cwd, excluded_folder):
            return False
    if answer.repository is None:
        return selection.include_unattributed
    if selection.repositories:
        for given_folder in selection.repositories:
            if is_inside(answer.repository, given_folder):
                return True
        return False
    return True


def key_of_transcript(projects_folder: Path, transcript: Path) -> SessionKey:
    """The session a session's own transcript, `<project>/<session id>.jsonl`, belongs to."""
    relative = transcript.relative_to(projects_folder)
    return SessionKey(relative.parts[0], relative.parts[1].removesuffix(".jsonl"))


def key_of_every_transcript(projects_folder: Path, transcripts: Sequence[Path]) -> list[SessionKey]:
    keys = []
    for transcript in transcripts:
        keys.append(key_of_transcript(projects_folder, transcript))
    return keys


def key_of_entry(entry: TimelineEntry) -> SessionKey:
    """The session an entry's transcript belongs to: a subagent's is under `<project>/<session id>/subagents/`."""
    parts = entry.raw_record.path.parts
    return SessionKey(parts[0], parts[1].removesuffix(".jsonl"))


def add_session(summary: RepositorySummary, session_entries: list[TimelineEntry]) -> None:
    """Count one session in its repository's line, as interactive, headless or other by its records' application."""
    summary.sessions += 1
    application = None
    for entry in session_entries:
        if entry.source_application is not None:
            application = entry.source_application
            break
    if application in INTERACTIVE_APPLICATIONS:
        summary.interactive_sessions += 1
    elif application in HEADLESS_APPLICATIONS:
        summary.headless_sessions += 1
    else:
        summary.other_sessions += 1


def add_activity(summary: RepositorySummary, repository_entries: list[TimelineEntry]) -> None:
    """Fill in a repository's days with a record, hours with agent activity, and first and last record."""
    moments = []
    days = set()
    for entry in repository_entries:
        moments.append(entry.started_at)
        # A day is a day in this Mac's local time, as a person reads a calendar.
        days.add(entry.started_at.astimezone().date())
    if not moments:
        return
    summary.active_days = len(days)
    summary.seconds_with_agent_activity = seconds_with_activity(moments)
    summary.first_record_at = min(moments)
    summary.last_record_at = max(moments)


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


def count_gone_sessions(
    desktop_sessions: dict[str, DesktopSession],
    known_sessions: set[str],
    finder: RepositoryFinder,
    selection: Selection,
    started_at: datetime,
    ended_at: datetime,
) -> dict[Path | None, int]:
    """How many sessions the desktop app knows of, in range and chosen, have no transcript, by repository.

    A session is in range when its file's times overlap the range. One
    whose file has no times, or no folder, is not counted: it cannot be
    placed in the range or a repository.
    """
    gone: dict[Path | None, int] = {}
    for session_id, desktop_session in desktop_sessions.items():
        if session_id in known_sessions or desktop_session.cwd is None:
            continue
        first = desktop_session.created_at
        last = desktop_session.last_activity_at or first
        if first is None or last is None:
            continue
        if last < started_at or first > ended_at + timedelta(seconds=1):
            continue
        answer = finder.find([desktop_session.cwd])[desktop_session.cwd]
        if not is_chosen(answer, selection):
            continue
        gone[answer.repository] = gone.get(answer.repository, 0) + 1
    return gone


def repository_order(summary: RepositorySummary) -> tuple[bool, str]:
    """Repositories by folder, with the sessions goodall could not place last."""
    return (summary.repository is None, str(summary.repository))


def count_steer(
    projects_folder: Path,
    entries_by_session: dict[SessionKey, list[TimelineEntry]],
    desktop_sessions: dict[str, DesktopSession],
) -> Steer:
    """The steer section: the person's actions by category, and each prompt on one of four lines.

    1. Typed in a session the person started: a prompt the transcript marks
       as the person's, in a session no desktop file marks as started by
       another (a session with no file counts here).
    2. Marked as typed, in a session another agent or the app started.
    3. Sent by another agent or a program: an SDK prompt, or a line whose
       actor label rule says another agent sent it.
    4. Undecided: a user line no rule could give an actor.
    """
    steer = Steer(
        prompts={TYPED_BY_THE_PERSON: 0, TYPED_IN_A_SESSION_ANOTHER_STARTED: 0, SENT_BY_ANOTHER: 0, UNDECIDED: 0}
    )
    person_prompt_lines: dict[Path, list[int]] = {}
    for session, session_entries in entries_by_session.items():
        desktop_session = desktop_sessions.get(session.session_id)
        if desktop_session is not None:
            steer.sessions_with_desktop_metadata += 1
        started_by_another = desktop_session is not None and desktop_session.started_by_another
        counted_lines = set()
        for entry in session_entries:
            # Interruptions are counted from the oversight moments, where
            # the records of one act are merged (build_report).
            if entry.actor == "human" and entry.category is not None and entry.kind != "interruption":
                steer.actions_by_category[entry.category] = steer.actions_by_category.get(entry.category, 0) + 1
            line = (entry.raw_record.path, entry.position)
            if entry.kind in PERSON_PROMPT_KINDS:
                if started_by_another:
                    steer.prompts[TYPED_IN_A_SESSION_ANOTHER_STARTED] += 1
                else:
                    steer.prompts[TYPED_BY_THE_PERSON] += 1
                if entry.position is not None:
                    person_prompt_lines.setdefault(Path(entry.raw_record.path), []).append(entry.position)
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
    """
    ordered = sorted(entries, key=lambda entry: entry.started_at)
    moments: list[OversightMoment] = []
    last_interruption_of_session: dict[SessionKey, datetime] = {}
    for entry in ordered:
        if entry.kind not in OVERSIGHT_KINDS:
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
        "active_days": summary.active_days,
        "hours_with_agent_activity": round(summary.seconds_with_agent_activity / 3600, 2),
        "first_record_at": format_moment(summary.first_record_at),
        "last_record_at": format_moment(summary.last_record_at),
        "sessions_known_to_be_gone": summary.sessions_known_to_be_gone,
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
            "sources_not_read": list(SOURCES_NOT_READ),
        },
        "repositories": repositories,
        "steer": {
            "actions_by_category": report.steer.actions_by_category,
            "prompts": report.steer.prompts,
            "sessions_with_desktop_metadata": report.steer.sessions_with_desktop_metadata,
            "prompts_marked_human_with_unusual_delivery": report.steer.prompts_marked_human_with_unusual_delivery,
        },
        "oversight": oversight,
        "problems": report.problems,
    }

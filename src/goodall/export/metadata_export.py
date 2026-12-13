"""`goodall export metadata`: a copy of a timeline to share, holding no text anyone wrote.

Called by goodall.command_line.cli. It applies ADR 0017's release steps to
a timeline (goodall.attribution.timeline) and writes the result to a
folder: `timeline.json`, a `README.md` saying what is in it and what is
not, and the `goodall-export.json` file by which goodall knows the folder
is its own. The rules are in docs/export/metadata-export.md; change both
together and raise METADATA_EXPORT_RULES_VERSION.

It works on two kinds of timeline:

- a preview, when `--since`, `--until` or `--repo` is given: built straight from
  Claude Code's projects folder, read in place, into a temporary folder
  that is deleted afterwards (goodall.attribution.timeline_preview). Only
  the sessions that worked in a repository given with `--repo` are read,
  or every session when none is given, and only what happened from the
  start of the `--since` day to the end of the `--until` day, in this
  Mac's time zone (`goodall report` takes the same two days). Every Antigravity
  conversation in `~/.gemini` is read too, whatever `--repo` says, since
  Antigravity keeps no folder for a conversation (Beads issue
  goodall-r6f9): its steps since that day are entries with source
  `antigravity` and no actor. `--output` is
  required, because there is no eval to hold a default. A session goodall
  started itself (ADR 0038) sits in that folder beside the person's and is
  left out, by its record in this account's log directory
  (goodall.capture.goodall_started_sessions), when its transcript bears
  that record out. The Codex threads on this Mac are read too, in place
  from Codex's own folders, chosen as goodall backfill and goodall report
  choose them (goodall.capture.backfill_inventory): with a record between
  the --since and --until days and, with --repo, in a repository given. Each is in no
  project.
- this account's eval's timeline otherwise, built again first when it is
  missing or was built by other rules, as `goodall timeline` does. The
  default folder is `exports/metadata` in the log directory. An entry from
  goodall's own records (source `goodall`: today, that goodall started an
  agent session, ADR 0038) is left out, since ADR 0038 keeps those
  sessions out of every export.

What it does to each entry (the release steps):

1. Every pointer into a raw record is dropped: its path, its line and its
   content block.
2. Each work block, session and repository gets an id that means
   something only inside this export: `work-block-1`, `session-1`,
   `project-1`, numbered in the order their first entry happened.
3. Every time is cut to the minute, in UTC; a duration is rounded to the
   second.
4. What is kept: time, duration, actor, kind, category, tool,
   application, outcome, in_subagent, source and source application, each
   a value from a fixed list (goodall.attribution.timeline_entries). Each
   is checked against its list again before anything is written
   (exported_entry_problems), so a mistake in a rule refuses the export
   rather than leaking.

Decisions a reader would otherwise reverse-engineer:

- A session is a Claude session's transcript with its subagents'
  transcripts, a Codex rollout file, or an Antigravity conversation (its
  folder in `brain/`, so its whole transcript and its chunks are one). ActivityWatch's events and notes
  belong to no session.
- A session's repository is the one goodall.capture.session_repositories
  places its transcript in, asked of git through the runner. A Codex
  session, an Antigravity conversation, a session in a folder that is in no repository, and one goodall
  cannot place are in no project: a wrong project is worse than none.
- The export is written in a folder beside the destination and swapped in
  when complete, and goodall replaces only a folder it made itself, as
  goodall export scout does (goodall.export.scout_export).
- The evidence header (goodall.export.evidence_header) comes first in the
  summary and the README, and in timeline.json under `evidence`. With
  `--incident`, it quotes the person's own words from their incident
  file, redacted, and then the README and the summary say that those
  words are the one text in the export.
- An incident file's context window (`[window]`, goodall-fxs6) cuts the
  export: only entries that started inside it are released, from every
  application, and sessions and projects are numbered among those alone.
  It is applied after the timeline is read and before anything is
  numbered, so an export with a window holds nothing that says what was
  outside it but a count. `timeline.json` names the window under `window`,
  cut to the minute like every other time. An incident file of version 3
  gives several numbered highlights, each with its own window
  (goodall-q55e): the export keeps what started inside any of them, and
  `timeline.json` names each under `highlights`, by number, in place of
  `window`.
- The README never calls the export "anonymous". What it holds can still
  show when and how long a person worked, and it says so
  (docs/strategy-briefs/human-maintained/storytelling-context.md: every
  claim exactly true today).
"""

import json
import shutil
import sqlite3
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path, PurePosixPath

import goodall
from goodall.attribution import timeline, timeline_command, timeline_preview
from goodall.attribution.timeline_claude import SUBAGENTS_FOLDER_NAME
from goodall.attribution.timeline_entries import (
    ACTORS,
    APPLICATIONS,
    CATEGORIES,
    IN_CLAUDE_PROJECTS,
    IN_CODEX_HOME,
    IN_LOG_DIRECTORY,
    KINDS,
    OUTCOMES,
    SOURCE_ANTIGRAVITY,
    SOURCE_APPLICATIONS,
    SOURCE_CLAUDE,
    SOURCE_CODEX,
    SOURCE_GOODALL,
    SOURCES,
    TOOLS,
    TimelineEntry,
    TimelineWorkBlock,
)
from goodall.capture import antigravity_family, backfill_inventory, claude_family, goodall_started_sessions
from goodall.capture.records import END_STATES
from goodall.capture.session_repositories import RepositoryFinder, repositories_of_sessions
from goodall.capture.source_applications import AgentSession
from goodall.capture.work_block_commands import Clock, find_eval_for_work_blocks
from goodall.core import exit_codes
from goodall.core.derived_folders import EXPORT_MARKER_FILE_NAME
from goodall.core.local_settings import read_local_settings
from goodall.core.runner import Runner
from goodall.core.terminal import Failure, Terminal
from goodall.export.evidence_header import (
    EVIDENCE_HEADER_RULES_VERSION,
    ContextWindow,
    EvidenceHeader,
    ExportFacts,
    HeaderEntry,
    IncidentReport,
    build_evidence_header,
    counted,
    read_incident_file,
)
from goodall.export.redaction import REDACTION_POLICY_VERSION, TERM_LIST_FILE_NAME, Redactor, read_term_list

# The version of the rules in docs/export/metadata-export.md: what an entry
# keeps, how ids are given and how times are cut.
METADATA_EXPORT_RULES_VERSION = "9"

# The files an export folder holds.
TIMELINE_FILE_NAME = "timeline.json"
README_FILE_NAME = "README.md"

# Where an eval's export goes unless --output says otherwise, inside the log directory.
DEFAULT_EVAL_EXPORT_FOLDER = Path("exports") / "metadata"

# The suffixes of the folder an export is built in, and of the one an
# earlier export is moved to while the new one is moved in, beside the destination.
BUILDING_SUFFIX = ".goodall-building"
SET_ASIDE_SUFFIX = ".goodall-earlier"

# What made the folder, in timeline.json and in the marker file.
MADE_BY = "goodall export metadata"

# The label rule of a Codex subagent's replay of its parent's history
# (goodall.attribution.actor_labels_codex): the parent already holds it.
CODEX_REPLAYED_FROM_PARENT = "codex_replayed_from_parent"

# What `made_from` says.
MADE_FROM_PREVIEW = "preview"
MADE_FROM_EVAL = "eval"

# The earliest moment a preview with no --since starts from, and the latest an eval's entries are read to.
EARLIEST = datetime(1970, 1, 1, tzinfo=UTC)
LATEST = datetime(9000, 1, 1, tzinfo=UTC)


@dataclass(frozen=True)
class MetadataExportRequest:
    """What the person asked `goodall export metadata` for.

    `repositories` are the folders given with --repo, as typed: they may
    be relative, start with `~`, or be a folder inside a repository.
    `incident` is the incident file given with --incident, read for the
    evidence header (goodall.export.evidence_header), or None. `until` is
    the last day a preview holds, whole, as `goodall report` takes it.
    `steps_only` leaves out the bookkeeping entries `goodall timeline`
    hides without --all (the same rule the setup page lists steps by,
    timeline_command.is_a_listed_step), so the count of steps in a history
    export made from that page equals the page's. `goodall export metadata`
    run by hand keeps every entry.
    """

    since: date | None
    repositories: list[Path]
    output: Path | None
    as_json: bool
    incident: Path | None = None
    until: date | None = None
    steps_only: bool = False

    @property
    def is_preview(self) -> bool:
        """True when the person asked for a preview of the history on this Mac rather than this eval's timeline."""
        return self.since is not None or self.until is not None or len(self.repositories) > 0


@dataclass
class MetadataExportResult:
    """What one run did, for both text and JSON output."""

    folder: Path | None = None
    made_from: str | None = None
    counts: dict[str, int] = field(default_factory=dict)
    evidence: EvidenceHeader | None = None
    warnings: list[Failure] = field(default_factory=list)
    failures: list[Failure] = field(default_factory=list)
    exit_code: int = exit_codes.SUCCESS


@dataclass
class TimelineRead:
    """A timeline read back, with what is needed to place each entry in a session and a project.

    - `repository_of_transcript` is keyed by a Claude session's own
      transcript, by the same path its entries' pointers use.
    - `problems` are the build's sentences about records it could not
      read. They name project folders and session ids, so they are counted
      and never shown (records_left_out_warning).
    - `folders` are the folders the entries' pointers lead into, by
      kept_in, so a moment given by file and line can be placed.
    """

    made_from: str
    entries: list[TimelineEntry]
    work_blocks: list[TimelineWorkBlock]
    rule_versions: dict[str, str]
    repository_of_transcript: dict[PurePosixPath, Path | None]
    problems: list[str]
    folders: dict[str, list[Path]] = field(default_factory=dict)


@dataclass
class ReleasedTimeline:
    """What timeline.json holds: facts about the export, then its work blocks, projects, sessions and entries."""

    about: dict[str, object]
    work_blocks: list[dict[str, object]]
    projects: list[dict[str, object]]
    sessions: list[dict[str, object]]
    entries: list[dict[str, object]]
    evidence: EvidenceHeader | None = None

    def as_json(self) -> dict[str, object]:
        """timeline.json's whole document."""
        document = dict(self.about)
        if self.evidence is not None:
            document["evidence"] = self.evidence.as_json()
        document["work_blocks"] = self.work_blocks
        document["projects"] = self.projects
        document["sessions"] = self.sessions
        document["entries"] = self.entries
        return document


def run_export_metadata(terminal: Terminal, runner: Runner, clock: Clock, request: MetadataExportRequest) -> int:
    """Run `goodall export metadata`, show the result, and return the exit code."""
    result = export_metadata(runner, clock, request)
    show_result(terminal, result, request.as_json)
    return result.exit_code


def export_metadata(runner: Runner, clock: Clock, request: MetadataExportRequest) -> MetadataExportResult:
    """Read the timeline asked for, release it, and write the export folder. Never raises for a problem on the disk."""
    result = MetadataExportResult()
    report: IncidentReport | None = None
    if request.incident is not None:
        report_or_failure = read_incident_file(Path(request.incident).expanduser())
        if isinstance(report_or_failure, Failure):
            return failed(result, report_or_failure)
        report = report_or_failure
    terms: list[str] = []
    if request.since is not None and request.until is not None and request.since > request.until:
        result.failures.append(range_backwards_failure(request.since, request.until))
        result.exit_code = exit_codes.USAGE_ERROR
        return result
    if request.is_preview:
        if request.output is None:
            result.failures.append(output_missing_failure())
            result.exit_code = exit_codes.USAGE_ERROR
            return result
        destination = Path(request.output).expanduser().absolute()
        log_directory_or_none = log_directory_of_this_account()
        failure = checked_destination(destination, log_directory_or_none)
        if failure is not None:
            return failed(result, failure)
        sessions_to_leave_out = goodall_started_session_ids(log_directory_or_none)
        if isinstance(sessions_to_leave_out, Failure):
            return failed(result, sessions_to_leave_out)
        reading = read_preview(runner, clock, request, claude_family.claude_projects_folder(), sessions_to_leave_out)
    else:
        eval_reading = find_eval_for_work_blocks()
        if isinstance(eval_reading, list):
            result.failures.extend(eval_reading)
            result.exit_code = exit_codes.ERROR
            return result
        log_directory = eval_reading.local_settings.log_directory.path
        destination = log_directory / DEFAULT_EVAL_EXPORT_FOLDER
        if request.output is not None:
            destination = Path(request.output).expanduser().absolute()
        failure = checked_destination(destination, log_directory)
        if failure is not None:
            return failed(result, failure)
        record_repo = eval_reading.local_settings.record_repo.path
        try:
            terms = read_term_list(record_repo / TERM_LIST_FILE_NAME)
        except (OSError, UnicodeDecodeError):
            terms = []
        reading = read_eval(runner, clock, record_repo, log_directory)
    if isinstance(reading, Failure):
        return failed(result, reading)
    if reading.problems:
        result.warnings.append(records_left_out_warning(len(reading.problems), reading.made_from))
    if not reading.entries:
        return failed(result, nothing_to_export_failure(request))
    if request.steps_only:
        reading.entries = [entry for entry in reading.entries if timeline_command.is_a_listed_step(entry)]
        if not reading.entries:
            return failed(result, nothing_to_export_failure(request))
    windows = report.windows_shared() if report is not None else ()
    outside_window_count = 0
    if windows:
        inside = []
        for entry in reading.entries:
            if inside_any_window(entry.started_at, windows):
                inside.append(entry)
            elif entry.source != SOURCE_GOODALL:
                outside_window_count += 1
        reading.entries = inside
        if not inside:
            return failed(result, nothing_in_window_failure())

    released = released_timeline(reading, clock())
    if report is not None and windows and report.highlights:
        highlights = []
        for highlight in report.highlights:
            assert highlight.window is not None
            highlights.append({"number": highlight.number, "window": window_document(highlight.window)})
        released.about["highlights"] = highlights
    elif report is not None and report.window is not None:
        released.about["window"] = window_document(report.window)
    problems = released_problems(released)
    if problems:
        return failed(result, release_refused_failure(problems))
    released.evidence = evidence_header_of(
        report, reading, released, Redactor(terms), request.is_preview, outside_window_count
    )
    result.evidence = released.evidence
    result.warnings.extend(released.evidence.warnings)
    try:
        write_export_folder(destination, released)
    except OSError as error:
        return failed(result, export_not_written_failure(destination, error))
    result.folder = destination
    result.made_from = reading.made_from
    result.counts = {
        "entries": len(released.entries),
        "sessions": len(released.sessions),
        "projects": len(released.projects),
        "work_blocks": len(released.work_blocks),
    }
    return result


def failed(result: MetadataExportResult, failure: Failure) -> MetadataExportResult:
    """`result` with one failure and the error exit code."""
    result.failures.append(failure)
    result.exit_code = exit_codes.ERROR
    return result


# ---------------------------------------------------------------------------
# Reading a timeline


def read_preview(
    runner: Runner,
    clock: Clock,
    request: MetadataExportRequest,
    projects_folder: Path,
    sessions_to_leave_out: set[str],
) -> TimelineRead | Failure:
    """Build a preview of the sessions asked for in a temporary folder, and read it back.

    A session whose id is in `sessions_to_leave_out` (a record says goodall
    started it) is not read at all, but only when its transcript bears the
    record out by opening as goodall's own run does
    (claude_family.opens_as_goodall_run). A record could have been written
    by hand; copying a work block trusts it no further
    (goodall.capture.agent_session_copies), and a preview must not drop
    work that copying would keep as the person's.
    """
    session_files = []
    for session_file in session_files_in(projects_folder):
        if session_file.stem in sessions_to_leave_out:
            agent_session = AgentSession(id=session_file.stem, folder=session_file.parent)
            if claude_family.opens_as_goodall_run(agent_session):
                continue
        session_files.append(session_file)
    given_folders = []
    for given in request.repositories:
        given_folders.append(given.expanduser().resolve())
    finder = RepositoryFinder(runner, given_folders=given_folders)
    # A folder given may be a worktree or a folder inside a repository, so
    # each is asked of git too, and stands for the repository git names.
    # One git cannot place (it is gone, or in no repository) stands for itself.
    given_repositories = []
    for folder, answer in finder.find(given_folders).items():
        if answer.repository is not None:
            given_repositories.append(answer.repository)
        else:
            given_repositories.append(folder)
    answers = repositories_of_sessions(finder, session_files)
    chosen = []
    repository_of_transcript: dict[PurePosixPath, Path | None] = {}
    for session_file in session_files:
        repository = answers[session_file].repository
        if given_repositories and repository not in given_repositories:
            continue
        chosen.append(session_file)
        repository_of_transcript[PurePosixPath(session_file.relative_to(projects_folder).as_posix())] = repository

    started_at = EARLIEST
    if request.since is not None:
        started_at = datetime(request.since.year, request.since.month, request.since.day).astimezone()
    now = clock()
    # The range ends at the last second before the day after --until, in
    # this Mac's zone: build_preview_timeline keeps the whole of its last
    # second, so a record at midnight that starts the next day stays out.
    ended_at = now
    ended_before: datetime | None = None
    if request.until is not None:
        day_after = request.until + timedelta(days=1)
        ended_before = datetime(day_after.year, day_after.month, day_after.day).astimezone()
        ended_at = min(now, ended_before - timedelta(seconds=1))
    problems: list[str] = []
    threads_by_folder = codex_threads_chosen(
        finder, given_folders, request.since is not None, started_at, problems, ended_before
    )

    # build_preview_timeline reads one Codex folder, so each Codex folder
    # that holds a chosen thread is built on its own, and the Claude
    # sessions are read with the first, as goodall report does.
    codex_folders: list[Path | None] = [*threads_by_folder]
    if not codex_folders:
        codex_folders.append(None)
    entries: list[TimelineEntry] = []
    metadata: dict[str, str] = {}
    with tempfile.TemporaryDirectory(prefix="goodall-metadata-export-") as temporary:
        for place, codex_folder in enumerate(codex_folders):
            # The Claude sessions and every Antigravity conversation are read
            # with the first folder. Every Antigravity conversation is read,
            # whatever --repo says: it keeps no folder to choose it by.
            claude_files = chosen if place == 0 else []
            gemini_folder = antigravity_family.gemini_folder() if place == 0 else None
            codex_threads = threads_by_folder[codex_folder] if codex_folder is not None else None
            output_folder = Path(temporary) / str(place)
            output_folder.mkdir()
            build = timeline_preview.build_preview_timeline(
                projects_folder,
                claude_files,
                started_at,
                ended_at,
                output_folder,
                now,
                codex_folder=codex_folder,
                codex_threads=codex_threads,
                gemini_folder=gemini_folder,
            )
            for problem in build.problems:
                if problem not in problems:
                    problems.append(problem)
            if not build.built:
                return timeline_not_built_failure(len(problems))
            try:
                for entry in timeline.read_entries_overlapping(build.timeline_file, started_at, ended_at):
                    # A Codex subagent's rollout opens with a replay of its
                    # parent's history, which the parent's rollout holds already.
                    if entry.label_rule == CODEX_REPLAYED_FROM_PARENT:
                        continue
                    entries.append(entry)
                if not metadata:
                    metadata = timeline.read_metadata(build.timeline_file)
            except sqlite3.Error:
                return timeline_not_built_failure(0)
    entries.sort(key=lambda entry: entry.started_at)
    folders: dict[str, list[Path]] = {IN_CLAUDE_PROJECTS: [projects_folder]}
    if threads_by_folder:
        folders[IN_CODEX_HOME] = list(threads_by_folder)
    return TimelineRead(
        made_from=MADE_FROM_PREVIEW,
        entries=entries,
        work_blocks=[],
        rule_versions=rule_versions_from(metadata),
        repository_of_transcript=repository_of_transcript,
        problems=problems,
        folders=folders,
    )


def codex_threads_chosen(
    finder: RepositoryFinder,
    given_folders: list[Path],
    has_since: bool,
    started_at: datetime,
    problems: list[str],
    ended_before: datetime | None = None,
) -> dict[Path, list[str]]:
    """The Codex threads on this Mac that a preview reads, by the Codex folder each is kept in.

    They are chosen as `goodall backfill` and `goodall report` choose them
    (goodall.capture.backfill_inventory): a thread with a record since the
    start of the --since day and before `ended_before` (the day after
    --until), and, when --repo is given, whose own folder
    is in a repository given, or inside a folder given. Goodall never
    starts a Codex thread (codex_family.opens_as_goodall_run), so none is
    left out as goodall's own. What cannot be read goes in `problems`.
    """
    selection = backfill_inventory.Selection(
        started_at=started_at if has_since else None, ended_before=ended_before, repos=tuple(given_folders)
    )
    threads, _ = backfill_inventory.threads_in_range(selection, problems)
    folders_of_threads = []
    for thread in threads:
        if thread.cwd is not None:
            folders_of_threads.append(thread.cwd)
    answers = finder.find(folders_of_threads)
    threads_by_folder: dict[Path, list[str]] = {}
    for thread in threads:
        if thread.cwd is not None:
            thread.repository = answers[thread.cwd].repository
        if not backfill_inventory.is_selected(thread.cwd, thread.repository, selection):
            continue
        if thread.folder is None:
            continue
        threads_by_folder.setdefault(thread.folder, []).append(thread.id)
    return threads_by_folder


def goodall_started_session_ids(log_directory: Path | None) -> set[str] | Failure:
    """The ids of the agent sessions goodall started itself, from their records in the log directory.

    A preview reads Claude Code's projects folder in place, where those
    sessions sit beside the person's, and ADR 0038 leaves them out of every
    export. With no log directory (goodall not set up on this account)
    goodall has started none, so there is nothing to leave out. A records
    folder that cannot be listed is a failure, not an empty set: goodall
    could not then tell its sessions from the person's.
    """
    if log_directory is None:
        return set()
    try:
        started_sessions = goodall_started_sessions.read_goodall_started_sessions(log_directory)
    except OSError:
        return goodall_started_sessions_unreadable_failure(log_directory)
    ids = set()
    for started_session in started_sessions:
        ids.add(started_session.agent_session_id)
    return ids


def session_files_in(projects_folder: Path) -> list[Path]:
    """Every Claude session's own transcript in a projects folder: `<project>/<session id>.jsonl`, sorted.

    A session is found by the rule the preview reads by
    (goodall.capture.claude_family.list_claude_sessions), so the sessions
    whose repository is asked about are the ones the preview can read.
    """
    session_files = []
    try:
        project_folders = sorted(projects_folder.iterdir())
    except OSError:
        return []
    for project_folder in project_folders:
        try:
            if not project_folder.is_dir():
                continue
            for claude_session in claude_family.list_claude_sessions(project_folder):
                transcript = project_folder / f"{claude_session}.jsonl"
                if transcript.is_file():
                    session_files.append(transcript)
        except OSError:
            # A project folder this account cannot read: its sessions are
            # passed over here, and the preview's build says so.
            continue
    return session_files


def read_eval(runner: Runner, clock: Clock, record_repo: Path, log_directory: Path) -> TimelineRead | Failure:
    """Read this eval's timeline, building it first when it is missing or was built by other rules."""
    timeline_file = timeline.timeline_file_in(log_directory)
    problems: list[str] = []
    if not timeline.is_current(timeline_file):
        build = timeline.build_timeline(log_directory, record_repo, clock())
        if not build.built:
            return timeline_not_built_failure(len(build.problems))
        problems = build.problems
    try:
        entries = timeline.read_entries_overlapping(timeline_file, EARLIEST, LATEST)
        work_blocks = timeline.read_work_blocks(timeline_file)
        metadata = timeline.read_metadata(timeline_file)
    except sqlite3.Error:
        return timeline_not_built_failure(0)

    # The Claude sessions' own transcripts the entries point into, to ask
    # which repository each worked in.
    transcripts_folder = log_directory
    session_files: list[Path] = []
    for entry in entries:
        if entry.source != SOURCE_CLAUDE or entry.raw_record.kept_in != IN_LOG_DIRECTORY:
            continue
        session_file = transcripts_folder / session_transcript_of(entry.raw_record.path)
        if session_file not in session_files:
            session_files.append(session_file)
    answers = repositories_of_sessions(RepositoryFinder(runner), session_files)
    repository_of_transcript: dict[PurePosixPath, Path | None] = {}
    for session_file, answer in answers.items():
        repository_of_transcript[PurePosixPath(session_file.relative_to(transcripts_folder).as_posix())] = (
            answer.repository
        )
    return TimelineRead(
        made_from=MADE_FROM_EVAL,
        entries=entries,
        work_blocks=work_blocks,
        rule_versions=rule_versions_from(metadata),
        repository_of_transcript=repository_of_transcript,
        problems=problems,
        folders={IN_LOG_DIRECTORY: [log_directory]},
    )


def rule_versions_from(metadata: dict[str, str]) -> dict[str, str]:
    """Every version of the rules that decided what the timeline holds, and this export's own."""
    rule_versions = {}
    for name in timeline.VERSIONS:
        rule_versions[name] = metadata.get(name, "")
    rule_versions["metadata_export_rules_version"] = METADATA_EXPORT_RULES_VERSION
    rule_versions["evidence_header_rules_version"] = EVIDENCE_HEADER_RULES_VERSION
    rule_versions["redaction_policy_version"] = REDACTION_POLICY_VERSION
    return rule_versions


# ---------------------------------------------------------------------------
# Releasing it


def session_transcript_of(path: PurePosixPath) -> PurePosixPath:
    """A Claude session's own transcript, from the path of it or of one of its subagents' transcripts.

    A subagent's is anywhere under `<project>/<session id>/subagents/`, at
    any depth, as goodall.attribution.timeline_claude reads them; the
    session's own is `<project>/<session id>.jsonl` beside that folder. The
    path may start with the folder the projects folder is in
    (`transcripts/` in the log directory), so the cut is at the first
    `subagents` folder that has a session folder and a project above it.
    """
    parts = path.parts
    for index in range(2, len(parts) - 1):
        if parts[index] == SUBAGENTS_FOLDER_NAME:
            return PurePosixPath(*parts[: index - 1], parts[index - 1] + ".jsonl")
    return path


def session_key_of(entry: TimelineEntry) -> PurePosixPath | None:
    """What makes an entry's session one: its Claude session's transcript, its Codex rollout file, or its
    Antigravity conversation's folder; None for none.

    An Antigravity step may be in the whole transcript or in a chunk, so
    its session is the conversation's folder, `<application folder>/brain/<id>`,
    the first three parts of its path.
    """
    if entry.source == SOURCE_CLAUDE and entry.raw_record.kept_in in (IN_LOG_DIRECTORY, IN_CLAUDE_PROJECTS):
        return session_transcript_of(entry.raw_record.path)
    if entry.source == SOURCE_CODEX:
        return entry.raw_record.path
    if entry.source == SOURCE_ANTIGRAVITY:
        return PurePosixPath(*entry.raw_record.path.parts[:3])
    return None


def minute_of(moment: datetime) -> str:
    """A moment cut to its minute, in UTC: `2026-11-16T09:35Z`."""
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%MZ")


def released_timeline(reading: TimelineRead, now: datetime) -> ReleasedTimeline:
    """The whole of timeline.json: the entries released, with their sessions, projects and work blocks numbered."""
    work_block_ids = []
    work_blocks: list[dict[str, object]] = []
    for number, work_block in enumerate(reading.work_blocks, start=1):
        work_block_id = f"work-block-{number}"
        work_block_ids.append(work_block_id)
        work_blocks.append(
            {
                "id": work_block_id,
                "started_at": minute_of(work_block.started_at),
                "ended_at": minute_of(work_block.ended_at),
                "end_state": work_block.end_state,
            }
        )

    # Entries are in time order, so the first time a session or a
    # repository is met is its first activity.
    session_ids: dict[PurePosixPath, str] = {}
    project_ids: dict[Path, str] = {}
    sessions: list[dict[str, object]] = []
    projects: list[dict[str, object]] = []
    entries: list[dict[str, object]] = []
    for entry in reading.entries:
        if entry.source == SOURCE_GOODALL:
            continue
        session_id = None
        project_id = None
        session_key = session_key_of(entry)
        if session_key is not None:
            repository = reading.repository_of_transcript.get(session_key)
            if repository is not None:
                if repository not in project_ids:
                    project_ids[repository] = f"project-{len(project_ids) + 1}"
                    projects.append({"id": project_ids[repository]})
                project_id = project_ids[repository]
            if session_key not in session_ids:
                session_ids[session_key] = f"session-{len(session_ids) + 1}"
                sessions.append({"id": session_ids[session_key], "project": project_id})
            session_id = session_ids[session_key]
        duration_seconds = None
        if entry.duration_seconds is not None:
            duration_seconds = round(entry.duration_seconds)
        entries.append(
            {
                "started_at": minute_of(entry.started_at),
                "duration_seconds": duration_seconds,
                "actor": entry.actor,
                "kind": entry.kind,
                "category": entry.category,
                "tool": entry.tool,
                "application": entry.application,
                "outcome": entry.outcome,
                "in_subagent": entry.in_subagent,
                "source": entry.source,
                "source_application": entry.source_application,
                "session": session_id,
                "project": project_id,
                "work_block": work_block_holding(entry, reading.work_blocks, work_block_ids),
            }
        )
    about: dict[str, object] = {
        "format": "goodall metadata export",
        "made_by": MADE_BY,
        "made_at": minute_of(now),
        "made_from": reading.made_from,
        "goodall_version": goodall.__version__,
        "rule_versions": reading.rule_versions,
    }
    return ReleasedTimeline(about, work_blocks, projects, sessions, entries)


def inside_any_window(moment: datetime, windows: tuple[ContextWindow, ...]) -> bool:
    """True when `moment` is inside one of the windows the person chose to share."""
    for window in windows:
        if window.holds(moment):
            return True
    return False


def window_document(window: ContextWindow) -> dict[str, str | None]:
    """A context window for timeline.json: each side to the minute in UTC, or None for a side left open."""
    return {
        "started_at": minute_of(window.started_at) if window.started_at is not None else None,
        "ended_at": minute_of(window.ended_at) if window.ended_at is not None else None,
    }


def evidence_header_of(
    report: IncidentReport | None,
    reading: TimelineRead,
    released: ReleasedTimeline,
    redactor: Redactor,
    of_history: bool,
    outside_window_count: int = 0,
) -> EvidenceHeader:
    """The evidence header for this export, from the timeline's entries and the export's own names for them.

    `of_history` is true for a preview of the history on this Mac, which
    has no eval: its header is worded for a person (goodall.export.evidence_header).
    `outside_window_count` is how many entries the incident file's context
    window left out; the header says so, and the export was cut to the
    window whenever the incident file gives one.

    `released.entries` holds one entry for each of `reading.entries` but
    goodall's own (released_timeline), in the same order, so the two are
    walked together to give each entry its session and project.
    """
    header_entries = []
    released_entries = iter(released.entries)
    for entry in reading.entries:
        if entry.source == SOURCE_GOODALL:
            continue
        released_entry = next(released_entries)
        session = released_entry["session"]
        project = released_entry["project"]
        header_entries.append(
            HeaderEntry(
                entry,
                session if isinstance(session, str) else None,
                project if isinstance(project, str) else None,
            )
        )
    rule_versions = released.about["rule_versions"]
    assert isinstance(rule_versions, dict)
    made_at = datetime.strptime(str(released.about["made_at"]), "%Y-%m-%dT%H:%MZ").replace(tzinfo=UTC)
    if of_history:
        # History has no eval, so no work block: the count is always 0, and
        # its reader knows the setup page's word, "steps" (goodall-yjv5).
        counts = [
            ("steps", len(released.entries)),
            ("sessions", len(released.sessions)),
            ("projects", len(released.projects)),
        ]
    else:
        counts = [
            ("entries", len(released.entries)),
            ("sessions", len(released.sessions)),
            ("projects", len(released.projects)),
            ("work blocks", len(released.work_blocks)),
        ]
    left_out = [
        "Withheld: every prompt, reply, tool input and output, note, title, address and path, because this "
        "export keeps only times and words from goodall's fixed lists.",
        "Left out: the sessions goodall started itself, which were not the person's work.",
    ]
    covers_window = report is not None and bool(report.windows_shared())
    if covers_window:
        assert report is not None
        step_word = "steps" if of_history else "entries"
        shared = "the windows shared" if len(report.windows_shared()) > 1 else "the window shared"
        left_out.append(f"Left out: what happened outside {shared} ({counted(outside_window_count, step_word)}).")
    facts = ExportFacts(
        sharing_level="metadata only",
        holds_agent_text=False,
        counts=counts,
        left_out=left_out,
        redaction_policy_version=REDACTION_POLICY_VERSION,
        goodall_version=str(released.about["goodall_version"]),
        rule_versions=dict(rule_versions),
        built_at=made_at,
        of_history=of_history,
        covers_window=covers_window,
    )
    return build_evidence_header(report, header_entries, facts, redactor, reading.folders)


def work_block_holding(
    entry: TimelineEntry, work_blocks: Sequence[TimelineWorkBlock], work_block_ids: Sequence[str]
) -> str | None:
    """The export's id of the work block an entry started in, or None when it started in none."""
    for work_block, work_block_id in zip(work_blocks, work_block_ids, strict=True):
        if work_block.started_at <= entry.started_at <= work_block.ended_at:
            return work_block_id
    return None


# Each column an exported entry keeps that is not a time, a number, a
# true-or-false or an export id, with the values it may hold.
LISTED_COLUMNS: dict[str, tuple[str, ...]] = {
    "actor": ACTORS,
    "kind": KINDS,
    "category": CATEGORIES,
    "tool": TOOLS,
    "application": APPLICATIONS,
    "outcome": OUTCOMES,
    "source": SOURCES,
    "source_application": SOURCE_APPLICATIONS,
}


def exported_entry_problems(entry: dict[str, object]) -> list[str]:
    """Each column of an exported entry whose value is not on its list; none when it may be written.

    A sentence names the column and never the value. The timeline already
    checked these, and this checks again because this is the door data
    leaves by: a rule's mistake must refuse the export, not leak through it.
    """
    problems = []
    for column, allowed_values in LISTED_COLUMNS.items():
        value = entry[column]
        if value is not None and value not in allowed_values:
            problems.append(f"{column} is not on its list")
    for column in ("session", "project", "work_block"):
        value = entry[column]
        if value is not None and not is_export_id(value):
            problems.append(f"{column} is not an id this export gave")
    if not isinstance(entry["in_subagent"], bool):
        problems.append("in_subagent is not true or false")
    return problems


def is_export_id(value: object) -> bool:
    """True for an id an export gives: `session-3`, `project-1`, `work-block-2`."""
    if not isinstance(value, str):
        return False
    prefix, _, number = value.rpartition("-")
    return prefix in ("session", "project", "work-block") and number.isdigit()


def released_problems(released: ReleasedTimeline) -> list[str]:
    """Everything in a released timeline that breaks the rules, as sentences that name columns, never values."""
    problems: set[str] = set()
    for entry in released.entries:
        problems.update(exported_entry_problems(entry))
    for work_block in released.work_blocks:
        if work_block["end_state"] is not None and work_block["end_state"] not in END_STATES:
            problems.add("a work block's end_state is not on its list")
    return sorted(problems)


# ---------------------------------------------------------------------------
# Writing it


def log_directory_of_this_account() -> Path | None:
    """The log directory local settings name, or None when there are none: a preview needs no eval."""
    settings_reading = read_local_settings()
    if isinstance(settings_reading, list):
        return None
    return settings_reading.log_directory.path


def checked_destination(destination: Path, log_directory: Path | None) -> Failure | None:
    """check_destination, with a folder that cannot be looked at made a failure rather than an error."""
    try:
        return check_destination(destination, claude_family.claude_config_folder(), log_directory)
    except OSError as error:
        return export_not_written_failure(destination, error)


def check_destination(destination: Path, claude_config_folder: Path, log_directory: Path | None) -> Failure | None:
    """Refuse a destination in Claude Code's folder, among an eval's records, or that goodall did not make.

    Raises OSError when a folder cannot be looked at.

    - `claude_config_folder` is Claude Code's own folder, which holds the
      projects folder a preview reads: nothing is ever written there, in
      either mode.
    - `log_directory` is this account's eval's, when there is one: inside it
      an export goes only in `exports/`, as goodall export scout's does.
    - A folder that already holds files is replaced only when an earlier
      `goodall export metadata` made it. A Scout export's folder has a
      marker file of the same name, so the marker's `built_by` is read too.
    """
    resolved = destination.resolve()
    resolved_claude_folder = claude_config_folder.resolve()
    if resolved == resolved_claude_folder or resolved_claude_folder in resolved.parents:
        return export_folder_inside_claude_folder_failure(destination)
    if log_directory is not None:
        resolved_log_directory = log_directory.resolve()
        exports_folder = (log_directory / DEFAULT_EVAL_EXPORT_FOLDER.parts[0]).resolve()
        inside_log_directory = resolved == resolved_log_directory or resolved_log_directory in resolved.parents
        if inside_log_directory and exports_folder not in resolved.parents:
            return export_folder_among_records_failure(destination)
    if not destination.exists():
        return None
    if not destination.is_dir():
        return export_folder_not_goodalls_failure(destination, "is a file")
    if is_an_earlier_metadata_export(destination):
        return None
    if any(destination.iterdir()):
        return export_folder_not_goodalls_failure(destination, "already holds files this command did not put there")
    return None


def is_an_earlier_metadata_export(folder: Path) -> bool:
    """True when `folder` holds the marker file an earlier `goodall export metadata` left. Raises OSError."""
    marker_file = folder / EXPORT_MARKER_FILE_NAME
    if not marker_file.is_file():
        return False
    try:
        marker = json.loads(marker_file.read_text(encoding="utf-8"))
    except ValueError:
        return False
    return isinstance(marker, dict) and marker.get("built_by") == MADE_BY


def write_export_folder(destination: Path, released: ReleasedTimeline) -> None:
    """Write the export in a folder beside `destination`, then swap it in. Raises OSError.

    The earlier export is moved aside before the new one is moved in, and
    deleted only after, so a failure at any step leaves one whole export at
    `destination`: the new one, or the earlier one put back.
    """
    building = destination.parent / (destination.name + BUILDING_SUFFIX)
    set_aside = destination.parent / (destination.name + SET_ASIDE_SUFFIX)
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        for leftover in [building, set_aside]:
            if leftover.exists():
                shutil.rmtree(leftover)
        building.mkdir()
        (building / TIMELINE_FILE_NAME).write_text(json.dumps(released.as_json(), indent=2) + "\n", encoding="utf-8")
        (building / README_FILE_NAME).write_text(readme_text(released.about, released.evidence), encoding="utf-8")
        marker = {
            "built_by": MADE_BY,
            "built_at": released.about["made_at"],
            "goodall_version": released.about["goodall_version"],
            "rules_versions": released.about["rule_versions"],
            "note": "goodall export metadata deletes and rebuilds this folder each time.",
        }
        (building / EXPORT_MARKER_FILE_NAME).write_text(json.dumps(marker, indent=2) + "\n", encoding="utf-8")
        if destination.exists():
            destination.rename(set_aside)
        try:
            building.rename(destination)
        except OSError:
            if set_aside.exists() and not destination.exists():
                set_aside.rename(destination)
            raise
    except OSError:
        shutil.rmtree(building, ignore_errors=True)
        raise
    shutil.rmtree(set_aside, ignore_errors=True)


def readme_text(about: dict[str, object], evidence: EvidenceHeader | None = None) -> str:
    """The README.md that travels with the export: the evidence header, what is in it, and what it can still reveal.

    The evidence header comes first, because it is what a reader of an
    incident looks for. When the person gave words in an incident file,
    the README says that those words, redacted, are the one text in it.
    """
    rule_versions = about["rule_versions"]
    assert isinstance(rule_versions, dict)
    made_from = "an eval's timeline"
    antigravity_note = ""
    if about["made_from"] == MADE_FROM_PREVIEW:
        made_from = "a preview of the Claude Code, Codex and Antigravity history on one Mac"
        antigravity_note = (
            "\nAntigravity keeps no folder for a conversation, so `--repo` does not choose its conversations: "
            "this preview\nholds every Antigravity conversation with a step since the day asked for, each one "
            "session, in no project.\nWho sent each Antigravity step is not recorded here: those entries have no "
            "actor.\n"
        )
    version_lines = []
    for name, version in rule_versions.items():
        version_lines.append(f"- {name}: {version}")
    versions_text = "\n".join(version_lines)
    holds_text = "It holds no text you or your agents wrote."
    evidence_text = ""
    if evidence is not None:
        evidence_text = "\n" + evidence.as_markdown()
        if evidence.holds_persons_words:
            holds_text = (
                "It holds no text you or your agents wrote, apart from the words you gave in your incident file, "
                "after redaction, in the Evidence section."
            )
    return f"""# A goodall metadata export

Made by `goodall export metadata`, goodall {about["goodall_version"]}, at {about["made_at"]} (UTC),
from {made_from}.
{evidence_text}
{holds_text} It is a list of what happened, in time order, as
goodall's timeline records it, with every pointer back to the records removed.

## What is in it

`timeline.json` holds one entry for each entry in goodall's timeline. A record with no time
that goodall can read, or that goodall could not read at all, is in no entry. Each entry says:

- when it started, in UTC, cut to the minute, and how long it lasted, to the second;
- who produced it: `human`, `ai` or `harness`, or nothing when no rule could say;
- what kind of thing it was, such as a typed prompt, a tool call or a tool's result;
- where the kind has one: the category of a person's action, the tool used, the application in
  front, and whether a tool's result was an error;
- which kind of record it came from and which application wrote it, and whether it happened
  inside a subagent;
- which session, project and work block it belongs to, if any.

Each of those values is a time, a number, true or false, or a word from a fixed list in
goodall's rules. A tool or an application that is not on its list appears as `other_tool` or
`other_application`, and every tool reached through MCP appears as `mcp_tool`.

Sessions and projects are numbered (`session-1`, `project-1`) in the order their first entry
happened, and work blocks (`work-block-1`) in the order they started. Those numbers mean
something only inside this export. A project is one git repository. A session in a folder that
is in no repository, one goodall could not place, and every Codex session are in no project.
A session whose folder has since been removed is placed by its path alone, so if that folder
was a repository of its own inside another, its session is counted in the outer one.
{antigravity_note}
## What is not in it

No prompt, reply, reasoning, tool input or tool output; no note; no window title or page
address; no file or folder path; no name of a repository, a project folder, a workstream, a
person or a Mac; and no session id or work block id from the original records.

## What it can still reveal

The times and lengths of activity remain. They show when and how long someone was at work, how
often they used which tools and applications, and how work was shared with agents. Someone who
already knows other facts about a person may be able to recognize them, or their working
habits, from those patterns. Read `timeline.json` before you share it.

## Versions

The rules that decided what each entry holds, by version:

{versions_text}
"""


# ---------------------------------------------------------------------------
# Failures


def output_missing_failure() -> Failure:
    """The failure for a preview export with no folder to write in."""
    return Failure(
        kind="metadata_export_output_missing",
        what_happened="Nothing was exported, because no folder was named to hold the export.",
        why=(
            "With --since, --until or --repo, goodall exports a preview of the Claude Code, Codex and Antigravity "
            "history on this Mac, which has no eval to hold it."
        ),
        what_to_do_next="Name a new or empty folder with --output, and run the command again.",
        commands_to_try=("goodall export metadata --since 2026-12-01 --output ~/goodall-metadata-export",),
    )


def range_backwards_failure(since: date, until: date) -> Failure:
    """The failure for a --since day later than the --until day."""
    return Failure(
        kind="metadata_export_range_backwards",
        what_happened=f"Nothing was exported, because --since {since} is after --until {until}.",
        why="A preview holds the days from --since to --until, both whole, so --since must not be later.",
        what_to_do_next="Give a --since day on or before the --until day, and run the command again.",
        commands_to_try=(
            f"goodall export metadata --since {until} --until {until} --output ~/goodall-metadata-export",
        ),
    )


def timeline_not_built_failure(problem_count: int) -> Failure:
    """The failure for a timeline that could not be built or read.

    The build's own sentences are not repeated: they name project folders
    and session ids, and this command's output is the kind that is pasted
    beside an export. Only how many there were is said.
    """
    return Failure(
        kind="metadata_export_timeline_unreadable",
        what_happened=(
            f"Nothing was exported, because the timeline could not be built or read ({problem_count} problems "
            "were found while building it)."
        ),
        why=(
            "The export is made from a timeline goodall builds from the records each time. What went wrong is not "
            "shown here, because it names folders and sessions."
        ),
        what_to_do_next=(
            "For this eval, run goodall timeline --rebuild, which shows what went wrong. For a preview, check that "
            "this account can read Claude Code's projects folder. Then run the command again."
        ),
    )


def goodall_started_sessions_unreadable_failure(log_directory: Path) -> Failure:
    """The failure for a preview when goodall cannot list the records of the sessions it started itself."""
    folder = log_directory / goodall_started_sessions.FOLDER_NAME
    return Failure(
        kind="metadata_export_goodall_sessions_unreadable",
        what_happened=f"Nothing was exported, because goodall could not read {folder}.",
        why=(
            "That folder lists the agent sessions goodall started itself, which an export leaves out. Without it, "
            "goodall cannot tell its own sessions from the person's."
        ),
        what_to_do_next=f"Check that this account can read {folder}, then run the command again.",
    )


def records_left_out_warning(problem_count: int, made_from: str) -> Failure:
    """The warning for records the timeline could not read: the export holds everything else.

    Only the count is said, for the reason in timeline_not_built_failure.
    """
    what_to_do_next = "Nothing needs doing to share what was exported."
    if made_from == MADE_FROM_EVAL:
        what_to_do_next += " To see which records, run goodall timeline --rebuild."
    return Failure(
        kind="metadata_export_records_left_out",
        what_happened=(
            f"Goodall met {problem_count} problems reading the records, so the export holds no entries from the "
            "records they are about."
        ),
        why="Which records they are is not shown here, because their names hold folder names and session ids.",
        what_to_do_next=what_to_do_next,
    )


def nothing_to_export_failure(request: MetadataExportRequest) -> Failure:
    """The failure for a timeline with no entries in what was asked for."""
    if request.is_preview:
        reasons = []
        next_steps = []
        if request.repositories:
            reasons.append("only sessions that worked in a repository given with --repo are read")
            next_steps.append("check that each folder given with --repo is in a git repository Claude Code was used in")
        if request.since is not None:
            reasons.append("only what happened since the start of the --since day is kept")
            next_steps.append("give an earlier date with --since")
        if request.until is not None:
            reasons.append("only what happened by the end of the --until day is kept")
            next_steps.append("give a later date with --until")
        return Failure(
            kind="metadata_export_nothing_to_export",
            what_happened="Nothing was exported, because no Claude Code session matched what was asked for.",
            why=f"In a preview, {' and '.join(reasons)}.",
            what_to_do_next=f"To export something, {', or '.join(next_steps)}.",
        )
    return Failure(
        kind="metadata_export_nothing_to_export",
        what_happened="Nothing was exported, because the eval's timeline holds no entries yet.",
        why="The timeline is built from what goodall has copied, which it does when a work block ends.",
        what_to_do_next="Run goodall start, work, and goodall stop, then run goodall export metadata again.",
    )


def nothing_in_window_failure() -> Failure:
    """The failure for an incident file whose context window holds none of the records read."""
    return Failure(
        kind="metadata_export_nothing_in_window",
        what_happened="Nothing was exported, because nothing happened inside the incident file's window.",
        why=(
            "With a [window] in the incident file, or a [highlight.window] for each highlight, the export keeps only "
            "what started inside those times."
        ),
        what_to_do_next=(
            "Widen the window on the setup page and press Make the export again; or change started_at and ended_at "
            "under [window], or under each [highlight.window], in the incident file, or take them out to export the "
            "whole range, and run the export again."
        ),
    )


def release_refused_failure(problems: list[str]) -> Failure:
    """The failure for an export that would hold a value off its list: nothing is written."""
    return Failure(
        kind="metadata_export_refused",
        what_happened=f"Nothing was exported, because the export would break its own rules ({'; '.join(problems)}).",
        why="Every value an export holds must come from a fixed list, so that no text anyone wrote can leave this way.",
        what_to_do_next=(
            "Report this to whoever looks after goodall, with the sentence above: one of goodall's rules is at fault."
        ),
    )


def export_folder_inside_claude_folder_failure(destination: Path) -> Failure:
    """The failure for a destination inside Claude Code's own folder."""
    return Failure(
        kind="metadata_export_folder_inside_claude_folder",
        what_happened=f"goodall did not export to {destination}, because it is inside Claude Code's own folder.",
        why="That folder holds Claude Code's history, which goodall only reads and never writes in.",
        what_to_do_next="Choose a folder outside Claude Code's folder with --output, and run the command again.",
    )


def export_folder_among_records_failure(destination: Path) -> Failure:
    """The failure for a destination in the log directory, outside its exports/ folder."""
    return Failure(
        kind="metadata_export_folder_inside_raw_records",
        what_happened=f"goodall did not export to {destination}, because it is in the log directory, outside exports/.",
        why="The log directory holds goodall's records, and a reader would take anything else there for one.",
        what_to_do_next=(
            "Leave --output out to use exports/metadata in the log directory, or choose a folder elsewhere."
        ),
    )


def export_folder_not_goodalls_failure(destination: Path, problem: str) -> Failure:
    """The failure for a destination goodall would have to delete something it did not make to use."""
    return Failure(
        kind="metadata_export_folder_not_goodalls",
        what_happened=f"goodall did not export to {destination}, because it {problem}. Nothing was changed.",
        why=(
            "Each export replaces the whole folder, and goodall replaces only a folder it made itself, which it "
            f"knows by the {EXPORT_MARKER_FILE_NAME} file it leaves inside."
        ),
        what_to_do_next="Choose a new or empty folder with --output, and run the command again.",
    )


def export_not_written_failure(destination: Path, error: OSError) -> Failure:
    """The failure for an export folder that could not be written."""
    reason = error.strerror or type(error).__name__
    return Failure(
        kind="metadata_export_not_written",
        what_happened=(
            f"goodall could not write the export to {destination}: {reason}. The last export, if any, is unchanged."
        ),
        why="The export is written in a folder beside the destination and then moved into place.",
        what_to_do_next=(
            f"Make sure this macOS user account can write to {destination.parent}, or choose another folder with "
            "--output. Then run the command again."
        ),
    )


# ---------------------------------------------------------------------------
# Output


def show_result(terminal: Terminal, result: MetadataExportResult, as_json: bool) -> None:
    """Show `result` as text, or as one JSON document whose keys are always the same."""
    if as_json:
        warnings = []
        for warning in result.warnings:
            warnings.append(warning.as_json())
        failures = []
        for failure in result.failures:
            failures.append(failure.as_json())
        folder = None
        if result.folder is not None:
            folder = str(result.folder)
        rule_versions = dict(timeline.VERSIONS)
        rule_versions["metadata_export_rules_version"] = METADATA_EXPORT_RULES_VERSION
        rule_versions["evidence_header_rules_version"] = EVIDENCE_HEADER_RULES_VERSION
        rule_versions["redaction_policy_version"] = REDACTION_POLICY_VERSION
        evidence = None
        if result.evidence is not None:
            evidence = result.evidence.as_json()
        terminal.write_json(
            {
                "exported": result.folder is not None,
                "folder": folder,
                "made_from": result.made_from,
                "counts": result.counts,
                "rule_versions": rule_versions,
                "evidence": evidence,
                "warnings": warnings,
                "failures": failures,
            }
        )
        return
    if result.folder is None:
        terminal.show_failures(result.failures)
        # A warning can say why nothing matched, such as a folder that could not be read.
        terminal.show_warnings(result.warnings)
        return
    if result.evidence is not None:
        terminal.show_paragraph("Evidence")
        terminal.show_facts(result.evidence.parts)
    holds_text = "with no text you or your agents wrote"
    if result.evidence is not None and result.evidence.holds_persons_words:
        holds_text = "with no text you or your agents wrote, apart from your incident file's words, redacted,"
    terminal.show_paragraph(f"Exported a copy of the timeline {holds_text} to {result.folder}.")
    made_from = "this eval"
    if result.made_from == MADE_FROM_PREVIEW:
        made_from = "a preview of the Claude Code, Codex and Antigravity history"
    # History has no eval, so its work blocks are always 0, and saying so tells
    # the person nothing; and its entries are the setup page's "steps". --json
    # keeps both counts by their names (goodall-yjv5).
    if result.made_from == MADE_FROM_PREVIEW:
        facts = [("Made from", made_from), ("Steps", str(result.counts["entries"]))]
    else:
        facts = [("Made from", made_from), ("Entries", str(result.counts["entries"]))]
    facts.append(("Sessions", str(result.counts["sessions"])))
    facts.append(("Projects", str(result.counts["projects"])))
    if result.made_from != MADE_FROM_PREVIEW:
        facts.append(("Work blocks", str(result.counts["work_blocks"])))
    terminal.show_facts(facts)
    terminal.show_paragraph(
        "It holds only times, durations and words from goodall's fixed lists. Those can still show when and how "
        "long you were at work. Read README.md and timeline.json in that folder before you share them. Nothing was "
        "sent anywhere."
    )
    terminal.show_warnings(result.warnings)

"""`goodall export metadata`: a copy of a timeline to share, holding no text from the sessions.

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
   application, outcome, in_subagent, source and agent app, each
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
  file, redacted: what they entered to make the export is what they mean
  to be read first (goodall-kmq9, rules version 11, the owner's request
  of 2026-12-14), so the export is no longer called "metadata only" once
  it holds them.
- The export has tiers by whose words it carries and when they were
  written (ADR 0047, docs/export/metadata-export.md, "The tiers"). The
  lowest holds what the person entered for the export. The next, asked
  for with `--notes-and-mistakes`, adds the notes and marked mistakes
  they recorded with goodall at the time, redacted
  (goodall.export.notes_and_mistakes), after the header. When the range
  holds none, that export is the lowest tier's, file for file, so
  nothing in it depends on what was asked for, only on what it holds.
- The tier above that, asked for with `--highlighted-records`
  (goodall-5rj.6), adds the records of the highlighted steps: each entry
  a highlight covers, from every application, gets its `record`, the part
  of its raw record that step is (goodall.attribution.step_records),
  passed through the redaction policy with the record repo's term list.
  An entry a range covers in a session the highlight does not name by its
  first or last step (a session working in parallel) gets `record` null:
  the person pointed at the stretch of time, not at that session's words.
  Every other entry is as the tiers below write it. It holds the tier
  below it, the annotations recorded at the time, as each tier holds the
  one below (ADR 0047's order). It means nothing without a highlight, so
  asking for it without one is a usage error rather than an export that
  quietly holds no record. The records are read where the timeline read
  them: the log directory's copies for an eval, and Claude Code's, Codex's
  and Antigravity's own folders, in place, for a preview of the history.
- The README says exactly which text the export holds and that it holds
  no other. Its list of what is not in the export is about the sessions
  and the records; of the person's own words it says that redaction
  replaces only what its patterns find.
- An incident file's context window (`[window]`, goodall-fxs6), and each
  highlight's (goodall-q55e), marks the steps to look at around what went
  wrong; it cuts nothing. The export holds the whole range chosen, every
  step from every application in the days and folders given (goodall-5cxp:
  rules version 10, at the owner's request of 2026-12-13, after rules 8 and
  9 had kept only what started inside a window). `timeline.json` names the
  window under `window`, cut to the minute like every other time, or each
  highlight under `highlights`, by number, with its window or null, and
  then `highlighted_entries`: how many of its entries the highlights cover
  (goodall.export.evidence_header.highlighted_entry_indexes), so the count of
  highlighted steps is never read as the count of the export.
- A preview asked for `--activity` also holds the person's own activity
  from ActivityWatch (goodall.attribution.work_block_activity, which the
  setup page's wizard reads too, so both add up the same time): only
  inside ended work blocks in the days chosen, whatever `--repo` says,
  as day totals and spans under `activity`, never as entries, so the
  count of steps and `highlighted_entries` stay the wizard's. Those work
  blocks, cut to the days, become the export's `work_blocks`, and each
  entry says which one it started in, so a gap between work blocks is not
  read as time away (the coordinator's default on goodall-cw4m.1). With
  no activity to hold, the export is the same, file for file, as one not
  asking (rules version 14).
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
from goodall.attribution import step_records, timeline, timeline_command, timeline_preview
from goodall.attribution.activity_summary import TOOL_NAMES
from goodall.attribution.timeline_claude import SUBAGENTS_FOLDER_NAME
from goodall.attribution.timeline_entries import (
    ACTORS,
    APPLICATIONS,
    CATEGORIES,
    IN_CLAUDE_PROJECTS,
    IN_CODEX_HOME,
    IN_GEMINI_FOLDER,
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
from goodall.attribution.work_block_activity import (
    ACTIVITY_KINDS,
    COVERS,
    WorkBlockActivity,
    activity_inside_work_blocks,
    work_block_id_of,
)
from goodall.capture import antigravity_family, backfill_inventory, claude_family, goodall_started_sessions
from goodall.capture.records import END_STATES
from goodall.capture.session_repositories import RepositoryFinder, repositories_of_sessions
from goodall.capture.source_applications import AgentSession
from goodall.capture.work_block_commands import Clock, find_eval_for_work_blocks
from goodall.core import exit_codes
from goodall.core.derived_folders import EXPORT_MARKER_FILE_NAME
from goodall.core.local_settings import ACCOUNT_MODES, read_local_settings
from goodall.core.runner import Runner
from goodall.core.terminal import Failure, Terminal
from goodall.export import notes_and_mistakes
from goodall.export.evidence_header import (
    EVIDENCE_HEADER_RULES_VERSION,
    SHARING_LEVEL_METADATA_ONLY,
    SHARING_LEVEL_WITH_ENTERED,
    SHARING_LEVEL_WITH_ENTERED_AND_HIGHLIGHTED_RECORDS,
    SHARING_LEVEL_WITH_ENTERED_AND_RECORDED,
    SHARING_LEVEL_WITH_ENTERED_RECORDED_AND_HIGHLIGHTED_RECORDS,
    SHARING_LEVEL_WITH_RECORDED_ALONE,
    ContextWindow,
    EvidenceHeader,
    ExportFacts,
    HeaderEntry,
    IncidentReport,
    TimeShown,
    build_evidence_header,
    counted,
    entered_for_the_export,
    highlighted_entry_indexes,
    highlighted_entry_indexes_in_named_sessions,
    read_incident_file,
    zone_named,
)
from goodall.export.redaction import REDACTION_POLICY_VERSION, TERM_LIST_FILE_NAME, Redactor, read_term_list

# The version of the rules in docs/export/metadata-export.md: what an entry
# keeps, how ids are given and how times are cut.
METADATA_EXPORT_RULES_VERSION = "16"

# The kind of failure local settings give when they are not there at all
# (goodall.core.local_settings): goodall was never set up on this account.
LOCAL_SETTINGS_MISSING = "local_settings_missing"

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
    run by hand keeps every entry. `notes_and_mistakes` asks for the tier
    above the lowest (`--notes-and-mistakes`): the notes and marked
    mistakes recorded with goodall in the range, redacted
    (goodall.export.notes_and_mistakes). `agent_apps_left_out` are the agent
    apps a preview leaves out whole, by their source in the timeline
    (activity_summary.TOOL_NAMES). The setup page offers it, because two
    agent apps can have worked in one folder, so leaving the folder out
    would leave out both, and because no folder can choose an Antigravity
    conversation. `activity` asks a preview for the person's own activity
    from ActivityWatch inside the work blocks of the days chosen
    (`--activity`, goodall.attribution.work_block_activity). An eval's
    export already holds ActivityWatch's entries, so it changes nothing
    there. `highlighted_records` asks for the tier above that
    (`--highlighted-records`): the records of the steps the incident file's
    highlights cover, redacted, with the notes and marked mistakes too.
    """

    since: date | None
    repositories: list[Path]
    output: Path | None
    as_json: bool
    incident: Path | None = None
    until: date | None = None
    steps_only: bool = False
    notes_and_mistakes: bool = False
    agent_apps_left_out: tuple[str, ...] = ()
    activity: bool = False
    highlighted_records: bool = False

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
    has_highlights: bool = False
    # True when the person asked for the notes and mistakes recorded at the
    # time; `counts` says how many the export holds, which may be none.
    asked_for_notes_and_mistakes: bool = False
    # True when a preview was asked for the person's own activity; `counts`
    # says on how many days the export holds it, which may be none.
    asked_for_activity: bool = False
    # True when the records of the highlighted steps were asked for; `counts`
    # says how many the export holds, which may be none.
    asked_for_highlighted_records: bool = False
    # The person's term list the words passed, when words leave and one was
    # looked for (None when there is no record repo to hold one), and
    # whether it is there. `--json` gives its path as `term_list` only when
    # it is there, and null otherwise: whether a term list was used.
    term_list: Path | None = None
    term_list_found: bool = False
    agent_apps_left_out: tuple[str, ...] = ()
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
    """What timeline.json holds: facts about the export, then its work blocks, projects, sessions and entries.

    `notes_and_mistakes` is empty in the lowest tier, and in the tier above
    it when the range holds none: the key is then left out, so the two
    exports are the same file for file. `activity` is None unless a preview
    was asked for it and holds some, for the same reason.
    """

    about: dict[str, object]
    work_blocks: list[dict[str, object]]
    projects: list[dict[str, object]]
    sessions: list[dict[str, object]]
    entries: list[dict[str, object]]
    evidence: EvidenceHeader | None = None
    notes_and_mistakes: list[dict[str, object]] = field(default_factory=list)
    notes_and_mistakes_markdown: str = ""
    activity: dict[str, object] | None = None
    # True when the records of the highlighted steps were asked for, so the
    # README says what a `record` of null means even when none is carried.
    records_asked_for: bool = False

    def as_json(self) -> dict[str, object]:
        """timeline.json's whole document."""
        document = dict(self.about)
        if self.evidence is not None:
            document["evidence"] = self.evidence.as_json()
        if self.notes_and_mistakes:
            document["notes_and_mistakes"] = self.notes_and_mistakes
        if self.activity is not None:
            document["activity"] = self.activity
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
    if request.highlighted_records and (report is None or not report.highlights):
        result.failures.append(no_highlight_failure(request.incident is not None))
        result.exit_code = exit_codes.USAGE_ERROR
        return result
    terms: list[str] = []
    record_repo_or_none: Path | None = None
    # Words leave only with an incident file (the person's own), the
    # annotations or the records. Then they pass the person's term list,
    # and one that is there and cannot be read stops the export, as
    # `goodall export scout --redact` does: exporting without it would
    # leave in the terms the person asked to have replaced.
    words_leave = report is not None or request.notes_and_mistakes or request.highlighted_records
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
        if words_leave:
            # Damaged settings are not "no setup": the record repo they
            # name may hold a term list, so exporting words without it could
            # leave in what the person asked to have replaced.
            damage = local_settings_damage()
            if damage:
                result.failures.extend(damage)
                result.exit_code = exit_codes.ERROR
                return result
        record_repo_or_none = record_repo_of_this_account()
        if words_leave and record_repo_or_none is not None:
            term_list = record_repo_or_none / TERM_LIST_FILE_NAME
            try:
                terms = read_term_list(term_list)
            except (OSError, UnicodeDecodeError):
                return failed(result, term_list_unreadable_failure(term_list))
            result.term_list = term_list
            result.term_list_found = term_list.exists()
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
        record_repo_or_none = record_repo
        term_list = record_repo / TERM_LIST_FILE_NAME
        try:
            terms = read_term_list(term_list)
        except (OSError, UnicodeDecodeError):
            if words_leave:
                return failed(result, term_list_unreadable_failure(term_list))
            terms = []
        if words_leave:
            result.term_list = term_list
            result.term_list_found = term_list.exists()
        reading = read_eval(runner, clock, record_repo, log_directory)
    if isinstance(reading, Failure):
        return failed(result, reading)
    # The person's own activity, asked for in a preview. Its work blocks
    # become the export's, so a gap between them is not read as time away;
    # with none to hold, nothing below differs from an export not asking.
    held_activity: WorkBlockActivity | None = None
    if request.activity and request.is_preview:
        result.asked_for_activity = True
        held_activity = activity_for_preview(request, reading.problems)
        if held_activity is not None:
            reading.work_blocks = held_activity.work_blocks
    if reading.problems:
        result.warnings.append(records_left_out_warning(len(reading.problems), reading.made_from))
    if not reading.entries:
        return failed(result, nothing_to_export_failure(request))
    if request.steps_only:
        reading.entries = [entry for entry in reading.entries if timeline_command.is_a_listed_step(entry)]
        if not reading.entries:
            return failed(result, nothing_to_export_failure(request))
    released = released_timeline(reading, clock())
    if held_activity is not None:
        released.activity = released_activity(held_activity, reading.work_blocks, released.work_blocks)
    if request.is_preview and request.agent_apps_left_out:
        # Said only when it is so, and for anyone who would read the export as all the agents' work.
        result.agent_apps_left_out = request.agent_apps_left_out
        released.about["agent_apps_left_out"] = list(request.agent_apps_left_out)
        if SOURCE_ANTIGRAVITY in request.agent_apps_left_out:
            # The key of rules version 12, when only Antigravity could be left out.
            released.about["antigravity_left_out"] = True
    if report is not None and report.highlights:
        highlights = []
        for highlight in report.highlights:
            window = None
            if highlight.window is not None:
                window = window_document(highlight.window)
            highlights.append({"number": highlight.number, "window": window})
        released.about["highlights"] = highlights
    elif report is not None and report.window is not None:
        released.about["window"] = window_document(report.window)
    # The tier above the lowest: the notes and mistakes recorded with goodall
    # in the range. When the range holds none, nothing below differs from the
    # lowest tier, so the two exports are the same file for file.
    gathered = notes_and_mistakes.Gathered()
    # The tier of the highlighted steps' records holds the one below it.
    if request.notes_and_mistakes or request.highlighted_records:
        result.asked_for_notes_and_mistakes = request.notes_and_mistakes
        if request.is_preview:
            gathered = notes_and_mistakes.gather(record_repo_or_none, request.since, request.until)
        else:
            gathered = notes_and_mistakes.gather(record_repo_or_none)
        if gathered.unreadable:
            result.warnings.append(notes_or_mistakes_left_out_warning(gathered.unreadable))
    redactor = Redactor(terms)
    recorded_counts = (
        gathered.count_of(notes_and_mistakes.KIND_NOTE),
        gathered.count_of(notes_and_mistakes.KIND_MISTAKE),
    )
    header_entries = header_entries_of(reading, released)
    records_carried: frozenset[int] = frozenset()
    in_other_sessions: frozenset[int] = frozenset()
    if request.highlighted_records:
        result.asked_for_highlighted_records = True
        released.records_asked_for = True
        records_carried, in_other_sessions = carry_highlighted_records(
            report, header_entries, reading.folders, released, redactor, result
        )
    released.evidence = evidence_header_of(
        report,
        header_entries,
        reading.folders,
        released,
        redactor,
        request.is_preview,
        recorded_counts,
        records_carried,
        len(in_other_sessions),
    )
    if gathered.recorded:
        work_block_of: dict[int, str | None] = {}
        work_block_ids = [str(work_block["id"]) for work_block in released.work_blocks]
        for place, words in enumerate(gathered.recorded):
            work_block_of[place] = work_block_at(words.occurred_at, reading.work_blocks, work_block_ids)
        released.notes_and_mistakes = notes_and_mistakes.released(gathered, redactor, work_block_of)
        shown = time_shown_for(report, request.is_preview)
        released.notes_and_mistakes_markdown = notes_and_mistakes.as_markdown(
            gathered, released.notes_and_mistakes, shown.text, REDACTION_POLICY_VERSION
        )
    problems = released_problems(released)
    if problems:
        return failed(result, release_refused_failure(problems))
    if report is not None and report.highlights:
        released.about["highlighted_entries"] = released.evidence.highlighted_entries
        result.has_highlights = True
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
        "highlighted_entries": released.evidence.highlighted_entries,
        "notes": recorded_counts[0],
        "mistakes": recorded_counts[1],
        "activity_days": activity_days_of(released.activity),
        "highlighted_records": len(records_carried),
    }
    return result


def carry_highlighted_records(
    report: IncidentReport | None,
    header_entries: list[HeaderEntry],
    folders: dict[str, list[Path]],
    released: ReleasedTimeline,
    redactor: Redactor,
    result: MetadataExportResult,
) -> tuple[frozenset[int], frozenset[int]]:
    """Give each released entry a highlight covers its `record`, redacted.

    Returns the places of the entries that hold one, and of the highlighted
    entries left without one because they are in a session no highlight
    names by its first or last step (highlighted_entry_indexes_in_named_sessions):
    a session working in parallel, whose words the person did not point at.

    `header_entries` and `released.entries` are in the same order. An
    entry a highlight covers whose record cannot be read, whose source
    keeps none (goodall.attribution.step_records), or that is in such
    another session, has `record` set to None, so a reader still sees that
    it was highlighted. Records that could not be read, and lines that are
    no longer the ones the timeline read, are counted in a warning each,
    never named.
    """
    named = highlighted_entry_indexes_in_named_sessions(report, header_entries, folders)
    indexes = []
    in_other_sessions = set()
    for index in highlighted_entry_indexes(report, header_entries, folders):
        if index in named:
            indexes.append(index)
            continue
        released.entries[index]["record"] = None
        in_other_sessions.add(index)
    entries = []
    for index in indexes:
        entries.append(header_entries[index].entry)
    problems: list[str] = []
    changed: list[str] = []
    records = step_records.records_of_steps(entries, folders, problems, changed)
    carried = set()
    for index, record in zip(indexes, records, strict=True):
        if record is None:
            released.entries[index]["record"] = None
            continue
        released.entries[index]["record"] = redacted_record(record, redactor)
        carried.add(index)
    if problems:
        result.warnings.append(highlighted_records_left_out_warning(len(problems)))
    if changed:
        result.warnings.append(highlighted_lines_changed_warning(len(changed)))
    return frozenset(carried), frozenset(in_other_sessions)


def redacted_record(value: object, redactor: Redactor, key: str | None = None) -> object:
    """A step's record with every text in it redacted, a dictionary's keys too.

    Redactor.redact_value leaves a dictionary's keys alone, because a
    transcript's keys are its format's. A tool's input is the agent's own,
    and its keys can be anything, a file's name among them, so here they
    pass through redaction like any other text. `key` is the key a value
    sits under, which tells redact_value when a text is an id.

    Two keys can redact to the same text (`Zebra.txt` and `zebra.txt`, with
    "Zebra" in the term list, are both `[TERM_1].txt`), and a dictionary
    holds one value for a key, so the second is told apart by a number
    after it, `[TERM_1].txt (2)`: no value is lost on the way out.
    """
    if isinstance(value, dict):
        redacted_dictionary: dict[object, object] = {}
        for item_key, item in value.items():
            item_key_text = item_key if isinstance(item_key, str) else None
            new_key = redactor.redact_text(item_key) if isinstance(item_key, str) else item_key
            if isinstance(new_key, str):
                new_key = key_not_yet_in(new_key, redacted_dictionary)
            redacted_dictionary[new_key] = redacted_record(item, redactor, item_key_text)
        return redacted_dictionary
    if isinstance(value, list):
        redacted_items = []
        for item in value:
            redacted_items.append(redacted_record(item, redactor, key))
        return redacted_items
    return redactor.redact_value(value, key)


def key_not_yet_in(key: str, dictionary: dict[object, object]) -> str:
    """`key`, or when `dictionary` holds it already, `key (2)`, `key (3)` and so on: the first it does not hold."""
    if key not in dictionary:
        return key
    number = 2
    while f"{key} ({number})" in dictionary:
        number += 1
    return f"{key} ({number})"


def activity_for_preview(request: MetadataExportRequest, problems: list[str]) -> WorkBlockActivity | None:
    """The person's own activity inside the work blocks of the preview's days; None when there is none to hold.

    It is read from the log directory and record repo local settings name,
    whatever --repo says: an application in front belongs to no
    repository. A work block's record that cannot be read goes in
    `problems`, which are counted and never shown.
    """
    log_directory = log_directory_of_this_account()
    record_repo = record_repo_of_this_account()
    if log_directory is None or record_repo is None or not log_directory.is_dir():
        return None
    activity = activity_inside_work_blocks(log_directory, record_repo, request.since, request.until, problems)
    if not activity.spans:
        return None
    return activity


def activity_days_of(activity: dict[str, object] | None) -> int:
    """How many days of the person's own activity a released timeline holds."""
    if activity is None:
        return 0
    days = activity["days"]
    assert isinstance(days, list)
    return len(days)


def record_repo_of_this_account() -> Path | None:
    """The record repo local settings name, or None when there are none: a preview needs no eval.

    A person sharing history may never have set goodall up to record, and
    then there are no notes or mistakes to find.
    """
    settings_reading = read_local_settings()
    if isinstance(settings_reading, list):
        return None
    return settings_reading.record_repo.path


def local_settings_damage() -> list[Failure]:
    """The failures of local settings that are there and cannot be used; empty when they are fine or there are none.

    Settings that are not there mean goodall was never set up to record on
    this account, and a preview needs none. Settings that are there and
    cannot be read or checked are another matter: each failure says what
    to fix, and the record repo they name may hold the person's term list.
    """
    settings_reading = read_local_settings()
    if not isinstance(settings_reading, list):
        return []
    damage = []
    for failure in settings_reading:
        if failure.kind != LOCAL_SETTINGS_MISSING:
            damage.append(failure)
    return damage


def time_shown_for(report: IncidentReport | None, of_history: bool) -> TimeShown:
    """How this export shows a time outside the evidence header: as the header itself does."""
    time_zone = None
    if report is not None and report.time_zone is not None:
        time_zone = zone_named(report.time_zone)
    return TimeShown(time_zone, of_history)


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
    work that copying would keep as the person's. A fork of such a session
    (claude --resume <id> --fork-session) has an id no record names but
    opens with what goodall gave the model, so it is left out the same way
    (agent_session_copies.is_fork_of_goodall_started_session).
    """
    session_files = []
    for session_file in session_files_in(projects_folder):
        if session_file.stem in sessions_to_leave_out:
            agent_session = AgentSession(id=session_file.stem, folder=session_file.parent)
            if claude_family.opens_as_goodall_run(agent_session):
                continue
        elif is_fork_of_a_session_goodall_started(session_file, sessions_to_leave_out):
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
    threads_by_folder: dict[Path, list[str]] = {}
    if SOURCE_CODEX not in request.agent_apps_left_out:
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
            # whatever --repo says: it keeps no folder to choose it by. The
            # person may leave all of an agent app out instead.
            claude_files = chosen if place == 0 and SOURCE_CLAUDE not in request.agent_apps_left_out else []
            gemini_folder = None
            if place == 0 and SOURCE_ANTIGRAVITY not in request.agent_apps_left_out:
                gemini_folder = antigravity_family.gemini_folder()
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
    if SOURCE_ANTIGRAVITY not in request.agent_apps_left_out:
        folders[IN_GEMINI_FOLDER] = [antigravity_family.gemini_folder()]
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


def is_fork_of_a_session_goodall_started(session_file: Path, goodall_started_ids: set[str]) -> bool:
    """True when the transcript is a fork of a session goodall started, borne out by its own opening.

    Reads the transcript's opening, so it is asked only when there are
    sessions goodall started.
    """
    if not goodall_started_ids:
        return False
    agent_session = AgentSession(id=session_file.stem, folder=session_file.parent)
    forked_from = claude_family.forked_from(agent_session)
    if forked_from is None or forked_from not in goodall_started_ids:
        return False
    return claude_family.opens_as_goodall_run(agent_session)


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
                "account_mode": work_block.account_mode,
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


def released_activity(
    activity: WorkBlockActivity, work_blocks: Sequence[TimelineWorkBlock], released_work_blocks: list[dict[str, object]]
) -> dict[str, object]:
    """What timeline.json holds under `activity`: each day's totals and each span, with the export's work block ids.

    A day's parts are rounded to the second each, and `not_watched_seconds`
    is what is left of its time inside work blocks, never below zero, as
    `goodall report --json` adds them up, so the two agree.
    """
    export_id_of: dict[str, object] = {}
    for work_block, released_work_block in zip(work_blocks, released_work_blocks, strict=True):
        export_id_of[work_block_id_of(work_block)] = released_work_block["id"]
    days: list[dict[str, object]] = []
    for totals in activity.days:
        applications: list[dict[str, object]] = []
        in_front_seconds = 0
        longest_first = sorted(totals.seconds_by_application.items(), key=lambda item: (-item[1], item[0]))
        for application, seconds in longest_first:
            applications.append({"application": application, "seconds": round(seconds)})
            in_front_seconds += round(seconds)
        work_block_seconds = round(totals.work_block_seconds)
        away_seconds = round(totals.away_from_keyboard_seconds)
        days.append(
            {
                "day": totals.day.isoformat(),
                "work_block_seconds": work_block_seconds,
                "applications": applications,
                "away_from_keyboard_seconds": away_seconds,
                "not_watched_seconds": max(0, work_block_seconds - in_front_seconds - away_seconds),
            }
        )
    spans: list[dict[str, object]] = []
    for span in activity.spans:
        spans.append(
            {
                "started_at": minute_of(span.started_at),
                "duration_seconds": round((span.ended_at - span.started_at).total_seconds()),
                "kind": span.kind,
                "application": span.application,
                "work_block": export_id_of.get(span.work_block_id),
            }
        )
    return {"covers": COVERS, "days": days, "spans": spans}


def window_document(window: ContextWindow) -> dict[str, str | None]:
    """A context window for timeline.json: each side to the minute in UTC, or None for a side left open."""
    return {
        "started_at": minute_of(window.started_at) if window.started_at is not None else None,
        "ended_at": minute_of(window.ended_at) if window.ended_at is not None else None,
    }


def header_entries_of(reading: TimelineRead, released: ReleasedTimeline) -> list[HeaderEntry]:
    """Each released entry as the evidence header sees it: the timeline's entry, with the export's session and project.

    `released.entries` holds one entry for each of `reading.entries` but
    goodall's own (released_timeline), in the same order, so the two are
    walked together, and the place of a header entry is the place of its
    released entry.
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
    return header_entries


def evidence_header_of(
    report: IncidentReport | None,
    header_entries: list[HeaderEntry],
    folders: dict[str, list[Path]],
    released: ReleasedTimeline,
    redactor: Redactor,
    of_history: bool,
    recorded_counts: tuple[int, int] = (0, 0),
    records_carried: frozenset[int] = frozenset(),
    in_other_sessions: int = 0,
) -> EvidenceHeader:
    """The evidence header for this export, from its entries (header_entries_of) and the export itself.

    `recorded_counts` is how many notes and how many mistakes recorded at
    the time the export carries after the header: (0, 0) in the lowest
    tier. `records_carried` are the places of the entries whose record it
    carries, redacted: the highlighted steps', in the tier above.
    `in_other_sessions` is how many highlighted steps it leaves as metadata
    because they are in a session no highlight names (carry_highlighted_records),
    which part 9 says. Part 9
    names the tier by what the export holds, never by what was asked for,
    so it is exactly true of the files beside it.

    `of_history` is true for a preview of the history on this Mac, which
    has no eval: its header is worded for a person (goodall.export.evidence_header).
    """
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
    entered = entered_for_the_export(report)
    notes, mistakes = recorded_counts
    withheld = "every prompt, reply, tool input and output, title, address and path"
    if records_carried:
        sharing_level = SHARING_LEVEL_WITH_ENTERED_AND_HIGHLIGHTED_RECORDS
        left_out = []
        if notes + mistakes > 0:
            sharing_level = SHARING_LEVEL_WITH_ENTERED_RECORDED_AND_HIGHLIGHTED_RECORDS
            left_out.append(
                f"After this header come {notes_and_mistakes.counted_words(notes, mistakes)} the person recorded "
                f"with goodall at the time, which passed redaction policy version {REDACTION_POLICY_VERSION}."
            )
        carries = "carries its record" if len(records_carried) == 1 else "carry their records"
        left_out.append(
            f"{counted(len(records_carried), 'highlighted steps')} {carries} in timeline.json, under `record`, "
            f"after redaction policy version {REDACTION_POLICY_VERSION}."
        )
        if in_other_sessions > 0:
            is_or_are, its = ("is", "its") if in_other_sessions == 1 else ("are", "their")
            from_where = "another session" if in_other_sessions == 1 else "other sessions"
            left_out.append(
                f"{counted(in_other_sessions, 'highlighted steps')} from {from_where} in the same stretch of time "
                f"{is_or_are} metadata only: {its} `record` is null."
            )
        left_out.append(f"Withheld: {withheld} outside the highlighted steps.")
    elif notes + mistakes > 0:
        sharing_level = SHARING_LEVEL_WITH_RECORDED_ALONE
        if entered:
            sharing_level = SHARING_LEVEL_WITH_ENTERED_AND_RECORDED
        left_out = [
            f"After this header come {notes_and_mistakes.counted_words(notes, mistakes)} the person recorded with "
            f"goodall at the time, which passed redaction policy version {REDACTION_POLICY_VERSION}.",
            f"Withheld: {withheld}.",
        ]
    elif entered:
        sharing_level = SHARING_LEVEL_WITH_ENTERED
        left_out = [f"Withheld: {withheld}, and every annotation recorded with goodall at the time."]
    else:
        sharing_level = SHARING_LEVEL_METADATA_ONLY
        left_out = [
            "Withheld: every prompt, reply, tool input and output, note, title, address and path, because this "
            "export keeps only times and words from goodall's fixed lists.",
        ]
    left_out.append("Left out: the sessions goodall started itself, which were not the person's work.")
    facts = ExportFacts(
        sharing_level=sharing_level,
        holds_agent_text=False,
        counts=counts,
        left_out=left_out,
        redaction_policy_version=REDACTION_POLICY_VERSION,
        goodall_version=str(released.about["goodall_version"]),
        rule_versions=dict(rule_versions),
        built_at=made_at,
        of_history=of_history,
        records_carried=records_carried,
    )
    return build_evidence_header(report, header_entries, facts, redactor, folders)


def work_block_holding(
    entry: TimelineEntry, work_blocks: Sequence[TimelineWorkBlock], work_block_ids: Sequence[str]
) -> str | None:
    """The export's id of the work block an entry started in, or None when it started in none."""
    for work_block, work_block_id in zip(work_blocks, work_block_ids, strict=True):
        if work_block.started_at <= entry.started_at <= work_block.ended_at:
            return work_block_id
    return None


def work_block_at(
    moment: datetime, work_blocks: Sequence[TimelineWorkBlock], work_block_ids: Sequence[str]
) -> str | None:
    """The export's id of the work block running at `moment`, or None: where a note or a mistake was recorded."""
    for work_block, work_block_id in zip(work_blocks, work_block_ids, strict=True):
        if work_block.started_at <= moment <= work_block.ended_at:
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
        if work_block["account_mode"] is not None and work_block["account_mode"] not in ACCOUNT_MODES:
            problems.add("a work block's account_mode is not on its list")
    for recorded in released.notes_and_mistakes:
        if recorded["kind"] not in notes_and_mistakes.RECORDED_KINDS:
            problems.add("a note or mistake's kind is not on its list")
        if recorded["actor"] not in ACTORS:
            problems.add("a note or mistake's actor is not on its list")
        if recorded["work_block"] is not None and not is_export_id(recorded["work_block"]):
            problems.add("a note or mistake's work_block is not an id this export gave")
    problems.update(released_activity_problems(released.activity))
    return sorted(problems)


def released_activity_problems(activity: dict[str, object] | None) -> set[str]:
    """Everything in the released activity off its list, as sentences that name columns, never values.

    The applications were named by listed_application already; this checks
    again because a window's title or a page's address must never leave.
    """
    problems: set[str] = set()
    if activity is None:
        return problems
    days = activity["days"]
    spans = activity["spans"]
    assert isinstance(days, list) and isinstance(spans, list)
    for day in days:
        for application in day["applications"]:
            if application["application"] not in APPLICATIONS:
                problems.add("an activity day's application is not on its list")
    for span in spans:
        if span["kind"] not in ACTIVITY_KINDS:
            problems.add("an activity span's kind is not on its list")
        if span["application"] is not None and span["application"] not in APPLICATIONS:
            problems.add("an activity span's application is not on its list")
        if not is_export_id(span["work_block"]):
            problems.add("an activity span's work_block is not an id this export gave")
    return problems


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
        readme = readme_text(
            released.about,
            released.evidence,
            released.notes_and_mistakes_markdown,
            released.activity is not None,
            holds_records_of_highlighted_steps(released),
            released.records_asked_for,
        )
        (building / README_FILE_NAME).write_text(readme, encoding="utf-8")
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


def agent_apps_in_words(sources: Sequence[str]) -> str:
    """These agent apps as a person says them, `Claude Code and Codex`, always in one order."""
    names = [name for source, name in TOOL_NAMES.items() if source in sources]
    if len(names) < 2:
        return "".join(names)
    return f"{', '.join(names[:-1])} and {names[-1]}"


def agent_apps_read_in_words(left_out: Sequence[str]) -> str:
    """The agent apps a preview read, which is every one but those left out."""
    return agent_apps_in_words([source for source in TOOL_NAMES if source not in left_out])


def holds_records_of_highlighted_steps(released: ReleasedTimeline) -> bool:
    """True when some entry of the export carries its record: the tier of the highlighted steps' records."""
    for entry in released.entries:
        if entry.get("record") is not None:
            return True
    return False


def readme_text(
    about: dict[str, object],
    evidence: EvidenceHeader | None = None,
    notes_and_mistakes_markdown: str = "",
    holds_activity: bool = False,
    holds_records: bool = False,
    records_asked_for: bool = False,
) -> str:
    """The README.md that travels with the export: the evidence header, what is in it, and what it can still reveal.

    The evidence header comes first, because it is what a reader of an
    incident looks for, and because it holds what the person entered for
    the export, which they mean to be read first (goodall-kmq9). The notes
    and mistakes recorded at the time follow it, in the tier that carries
    them (`notes_and_mistakes_markdown`, empty otherwise). The README then
    says exactly which text the export holds, and that it holds no other.
    `holds_records` is true in the tier that carries the highlighted steps'
    records: then what it says the export does not hold is said of the
    steps outside the highlights. `records_asked_for` is true whenever
    `--highlighted-records` was asked for: then the README says what a
    `record` of null means, even when no highlighted step has a record,
    since every highlighted entry then has the key.
    """
    rule_versions = about["rule_versions"]
    assert isinstance(rule_versions, dict)
    made_from = "an eval's timeline"
    agent_apps_note = ""
    if about["made_from"] == MADE_FROM_PREVIEW:
        left_out = about.get("agent_apps_left_out", [])
        assert isinstance(left_out, list)
        made_from = f"a preview of the {agent_apps_read_in_words(left_out)} history on one Mac"
        if SOURCE_ANTIGRAVITY not in left_out:
            agent_apps_note += (
                "\nAntigravity keeps no folder for a conversation, so `--repo` does not choose its conversations: "
                "this preview\nholds every Antigravity conversation with a step since the day asked for, each one "
                "session, in no project.\nWho sent each Antigravity step is not recorded here: those entries have no "
                "actor.\n"
            )
        if left_out:
            was, it = ("was", "it") if len(left_out) == 1 else ("were", "them")
            agent_apps_note += (
                f"\n{agent_apps_in_words(left_out)} {was} left out of this export by the person who made it, so any "
                f"work done\nwith {it} in these days is not here.\n"
            )
    version_lines = []
    for name, version in rule_versions.items():
        version_lines.append(f"- {name}: {version}")
    versions_text = "\n".join(version_lines)
    holds_persons_words = evidence is not None and evidence.holds_persons_words
    holds_recorded = notes_and_mistakes_markdown != ""
    holds_text = "It holds no text you or your agents wrote."
    not_in_it_note = "no note; "
    if holds_persons_words and holds_recorded:
        holds_text = (
            "It opens with what you entered when you made it (what happened, what was harmed, and your note on "
            "each highlight), after redaction, in the Evidence section. The annotations you recorded with "
            "goodall at the time follow, after redaction. It holds no other text you or your agents wrote."
        )
        not_in_it_note = ""
    elif holds_recorded:
        holds_text = (
            "It holds the annotations you recorded with goodall at the time, after redaction, and no other "
            "text you or your agents wrote."
        )
        not_in_it_note = ""
    elif holds_persons_words:
        holds_text = (
            "It opens with what you entered when you made it (what happened, what was harmed, and your note on "
            "each highlight), after redaction, in the Evidence section. It holds no other text you or your agents "
            "wrote, and none of the annotations recorded with goodall at the time."
        )
        not_in_it_note = "no annotation recorded with goodall at the time; "
    not_in_it_opening = "No prompt"
    records_in_it = ""
    if holds_records:
        opening = ""
        if holds_persons_words:
            opening = (
                "It opens with what you entered when you made it (what happened, what was harmed, and your note on "
                "each highlight), after redaction, in the Evidence section. "
            )
        annotations = ""
        if holds_recorded:
            annotations = "The annotations you recorded with goodall at the time follow, after redaction. "
        holds_text = (
            f"{opening}{annotations}It holds the records of the steps you highlighted, the words you and your "
            "agents wrote in them, after redaction. It holds no other text you or your agents wrote."
        )
        # What the list below says is not in the export is true only of the steps outside the highlights.
        not_in_it_opening = "Outside the highlighted steps: no prompt"
        not_in_it_note = "" if holds_recorded else "no annotation recorded with goodall at the time; "
        records_in_it = (
            "\nEach step a highlight covers also has its `record`: the part of the raw record that step is (a "
            "prompt, a reply, the agent's reasoning, a tool call with its input, or a tool's result), after "
            "redaction. Of the record, only those words are carried, with what says which they are (its type, a "
            "message's role, whether a result was an error): its own ids, the tool's own name, its times to the "
            "second and everything else in it are not.\n"
        )
    if records_asked_for:
        records_in_it += (
            "\nA highlighted step has `record` set to null when this export does not carry its words: a step of "
            "another session that a highlight's stretch of time covers, which stays metadata only; a compaction, "
            "whose words retell other steps; a copy of another session's step; an attachment Claude Code added to "
            "a session (a CLAUDE.md it read, a file's contents, a task's output), unless it is a prompt you queued "
            "while the agent was busy; a step from ActivityWatch, or one of your notes or marked mistakes, whose "
            "words never leave this way; and a step whose raw record could not be read, or has changed since "
            "goodall's timeline read it. No step outside the highlights has a `record`.\n"
        )
    # The list under "What is not in it" is about the sessions and the
    # records. Words the person wrote themselves may name anything, and
    # redaction replaces only what its patterns find, so the README says so
    # rather than promise more than is true.
    own_words_note = ""
    if holds_records:
        and_yours = ""
        if holds_persons_words or holds_recorded:
            and_yours = ", and the words you wrote yourself,"
        own_words_note = (
            f"\nThat is about the steps outside the highlights. The words of the highlighted steps' records{and_yours} "
            "are in it as they were written, but for what the redaction policy's patterns replaced. They may still "
            "name a person, a customer, a file or a project, and a tool's result may hold a whole file: read them "
            "before you share this.\n"
        )
    elif holds_persons_words or holds_recorded:
        own_words = "what you entered when you made this export"
        if holds_recorded and holds_persons_words:
            own_words += ", and your annotations"
        elif holds_recorded:
            own_words = "your annotations"
        own_words_note = (
            f"\nThat is about your sessions and the records goodall read. The words you wrote yourself ({own_words}) "
            "are in it as you wrote them, but for what the redaction policy's patterns replaced. They may still "
            "name a person, a file or a project: read them before you share this.\n"
        )
    evidence_text = ""
    if evidence is not None:
        evidence_text = "\n" + evidence.as_markdown()
    if holds_recorded:
        evidence_text += "\n" + notes_and_mistakes_markdown
    recorded_in_it = ""
    if holds_recorded:
        recorded_in_it = (
            "\n`timeline.json` also holds `notes_and_mistakes`: each annotation above (a note, or a mistake marked), "
            "with its kind, the minute it is about (`occurred_at`) and was written (`written_at`), who wrote it "
            "(`actor`), its work block if any, and its words after redaction.\n"
        )
    activity_in_it = ""
    activity_reveals = ""
    if holds_activity:
        # Said so that the activity is never read as all of the person's day,
        # nor a gap between work blocks as time away. The wording is the
        # owner's (on pull request 480): the gap is not included in this
        # export, never that it was not recorded, because an ActivityWatch
        # copy can hold window events from outside every work block
        # (goodall-g2g), and this export leaves those out.
        activity_in_it = (
            "\n`timeline.json` also holds `activity`: your own activity as ActivityWatch recorded it on this Mac, "
            "only inside the work blocks listed under `work_blocks`, each cut to the days chosen. For each day it "
            "gives the time inside work blocks, the part at the keyboard by the application in front, the part "
            "away from the keyboard, and the part when ActivityWatch saw no window in front; `spans` gives each "
            "stretch, its start cut to the minute and its length to the second. An application goodall does not "
            "list is `other_application`. The agents' steps cover the whole of the days chosen, and the activity "
            "only the work blocks. Time between work blocks will not be included in this export.\n"
        )
        activity_reveals = (
            " The activity's days are in this Mac's time zone, so beside the times in UTC they show how far that "
            "zone is from UTC."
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
{agent_apps_note}{recorded_in_it}{records_in_it}{activity_in_it}
## What is not in it

{not_in_it_opening}, reply, reasoning, tool input or tool output; {not_in_it_note}no window title or page
address; no file or folder path; no name of a repository, a project folder, a workstream, a
person or a Mac; and no session id or work block id from the original records.
{own_words_note}
## What it can still reveal

The times and lengths of activity remain. They show when and how long someone was at work, how
often they used which tools and applications, and how work was shared with agents. Someone who
already knows other facts about a person may be able to recognize them, or their working
habits, from those patterns.{activity_reveals} Read `timeline.json` before you share it.

## Versions

The rules that decided what each entry holds, by version:

{versions_text}
"""


def show_term_list(terminal: Terminal, result: MetadataExportResult) -> None:
    """Say which term list the records passed, or that there was none and where one goes, as Scout's --redact does."""
    if result.term_list is None:
        terminal.show_paragraph(
            "No record repo is set up on this account, so there is no term list, and no names were replaced. "
            "To have the names of people, customers and projects replaced, set goodall up with goodall onboard, "
            "write them in redaction-terms.txt in its record repo, one per line, and run the command again."
        )
    elif result.term_list_found:
        terminal.show_paragraph(f"The words passed your term list, {result.term_list}.")
    else:
        terminal.show_paragraph(
            f"There is no term list at {result.term_list}, so no names were replaced. To have the names of people, "
            "customers and projects replaced, write them in that file, one per line, and run the command again."
        )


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


def notes_or_mistakes_left_out_warning(unreadable_count: int) -> Failure:
    """The warning for notes or mistakes in the record repo that could not be read: the export holds the rest.

    Only the count is said: a record's file name holds the contributor's id.
    """
    return Failure(
        kind="metadata_export_notes_or_mistakes_left_out",
        what_happened=(
            f"Goodall could not read {unreadable_count} of the annotations (notes, and mistakes marked) in the "
            "record repo, so the export does not hold them."
        ),
        why="Which files they are is not shown here, because their names hold a contributor's id.",
        what_to_do_next=("Nothing needs doing to share what was exported. To see which records, run goodall logs."),
    )


def term_list_unreadable_failure(term_list: Path) -> Failure:
    """The failure for a term list that is there and cannot be read as text, when the export carries words.

    The same kind and words as `goodall export scout --redact`'s
    (goodall.export.scout_export), so a person meets one failure for one problem.
    """
    return Failure(
        kind="term_list_unreadable",
        what_happened=f"goodall could not read your term list, {term_list}, as text. Nothing was exported.",
        why=(
            "The words this export carries pass every term in that file. Exporting without it would leave in the "
            "terms you asked to have replaced."
        ),
        what_to_do_next=(
            "Save the file as plain text (UTF-8) with one term per line, and make sure this macOS user account "
            "can read it. Then run goodall export metadata again."
        ),
    )


def no_highlight_failure(incident_given: bool) -> Failure:
    """The usage failure for asking for the highlighted steps' records with no highlight to say which steps."""
    if incident_given:
        what_happened = (
            "Nothing was exported, because --highlighted-records was asked for and the incident file highlights no "
            "step."
        )
    else:
        what_happened = "Nothing was exported, because --highlighted-records was asked for without --incident."
    return Failure(
        kind="metadata_export_no_highlight",
        what_happened=what_happened,
        why=(
            "That export holds the records of the steps you highlighted, and the highlights are in the incident "
            "file. With none, it would hold no record."
        ),
        what_to_do_next=(
            "Give --incident an incident file with at least one [[highlight]] naming the step or steps to share, or "
            "leave --highlighted-records out. Then run the command again."
        ),
    )


def highlighted_records_left_out_warning(problem_count: int) -> Failure:
    """The warning for highlighted steps whose records could not be read: the export holds the rest.

    Only the count is said, for the reason in timeline_not_built_failure.
    """
    return Failure(
        kind="metadata_export_highlighted_records_left_out",
        what_happened=(
            f"Goodall could not read {problem_count} of the files the highlighted steps' records are in, so those "
            "steps carry no record (their `record` is null)."
        ),
        why="Which files they are is not shown here, because their names hold folder names and session ids.",
        what_to_do_next=(
            "Nothing needs doing to share what was exported. If a file was moved or deleted since, the record is "
            "gone from this Mac too."
        ),
    )


def highlighted_lines_changed_warning(changed_count: int) -> Failure:
    """The warning for highlighted steps whose line is no longer the one the timeline read: they carry no record.

    Only the count is said, for the reason in timeline_not_built_failure.
    """
    lines, are, ones = ("line", "is", "one") if changed_count == 1 else ("lines", "are", "ones")
    return Failure(
        kind="metadata_export_highlighted_lines_changed",
        what_happened=(
            f"{changed_count} highlighted {lines} in the raw records {are} no longer the {ones} goodall's timeline "
            "read there, so those steps carry no record (their `record` is null)."
        ),
        why=(
            "A step's record is found by its line, and a line with another time may hold another step's words. "
            "The file was replaced since the timeline was built."
        ),
        what_to_do_next=(
            "Nothing needs doing to share what was exported. To carry those records, run goodall timeline --rebuild, "
            "check that the incident file's highlights still name the steps you mean, and run the command again."
        ),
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
        term_list = None
        if result.term_list is not None and result.term_list_found:
            term_list = str(result.term_list)
        terminal.write_json(
            {
                "exported": result.folder is not None,
                "folder": folder,
                "made_from": result.made_from,
                "counts": result.counts,
                "rule_versions": rule_versions,
                "evidence": evidence,
                "term_list": term_list,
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
    holds_persons_words = result.evidence is not None and result.evidence.holds_persons_words
    recorded = result.counts["notes"] + result.counts["mistakes"]
    holds_text = "with no text you or your agents wrote"
    if holds_persons_words:
        holds_text = (
            "that opens with what you entered for it, redacted, and holds no other text you or your agents wrote,"
        )
    if recorded > 0:
        holds_text = (
            "with the annotations you recorded with goodall at the time, redacted, and no other text you or "
            "your agents wrote,"
        )
    if recorded > 0 and holds_persons_words:
        holds_text = (
            "that opens with what you entered for it, then the annotations you recorded with goodall at the "
            "time, all redacted, and holds no other text you or your agents wrote,"
        )
    records_carried = result.counts["highlighted_records"]
    if records_carried > 0:
        opening = "that holds "
        if holds_persons_words:
            opening = "that opens with what you entered for it, then holds "
        annotations = ""
        if recorded > 0:
            annotations = "the annotations you recorded with goodall at the time and "
        holds_text = (
            f"{opening}{annotations}the records of the steps you highlighted, all redacted, and no other text you "
            "or your agents wrote,"
        )
    terminal.show_paragraph(f"Exported a copy of the timeline {holds_text} to {result.folder}.")
    made_from = "this eval"
    if result.made_from == MADE_FROM_PREVIEW:
        made_from = "a preview of the Claude Code, Codex and Antigravity history"
        if result.agent_apps_left_out:
            made_from = (
                f"a preview of the {agent_apps_read_in_words(result.agent_apps_left_out)} history, with "
                f"{agent_apps_in_words(result.agent_apps_left_out)} left out"
            )
    # History has no eval, so its work blocks are always 0, and saying so tells
    # the person nothing; and its entries are the setup page's "steps". --json
    # keeps both counts by their names (goodall-yjv5).
    if result.made_from == MADE_FROM_PREVIEW:
        facts = [("Made from", made_from), ("Steps", str(result.counts["entries"]))]
    else:
        facts = [("Made from", made_from), ("Entries", str(result.counts["entries"]))]
    # Said beside the whole count, so the highlighted steps are never read as the export (goodall-5cxp).
    if result.has_highlights:
        highlighted_name = "Highlighted steps" if result.made_from == MADE_FROM_PREVIEW else "Highlighted entries"
        facts.append((highlighted_name, str(result.counts["highlighted_entries"])))
    if records_carried > 0:
        facts.append(("Highlighted steps with their records", f"{records_carried}, redacted"))
    facts.append(("Sessions", str(result.counts["sessions"])))
    facts.append(("Projects", str(result.counts["projects"])))
    if result.made_from != MADE_FROM_PREVIEW:
        facts.append(("Work blocks", str(result.counts["work_blocks"])))
    if recorded > 0:
        facts.append(("Notes", str(result.counts["notes"])))
        facts.append(("Mistakes marked", str(result.counts["mistakes"])))
    if result.counts["activity_days"] > 0:
        facts.append(("Days of your activity", f"{result.counts['activity_days']}, inside work blocks only"))
    terminal.show_facts(facts)
    if result.asked_for_notes_and_mistakes and recorded == 0:
        days = "in these days" if result.made_from == MADE_FROM_PREVIEW else "in this eval"
        terminal.show_paragraph(
            f"No annotation was recorded with goodall {days}, so this export is the same as one made without "
            "asking for them."
        )
    if result.asked_for_activity and result.counts["activity_days"] == 0:
        terminal.show_paragraph(
            "Goodall recorded none of your activity inside a work block in these days, so this export is the same "
            "as one made without asking for it."
        )
    if result.asked_for_highlighted_records and records_carried == 0:
        terminal.show_paragraph(
            "None of the highlighted steps has a record goodall could read, so this export holds no record."
        )
    if result.asked_for_highlighted_records:
        show_term_list(terminal, result)
    rest = "Everything else in it is times, durations and words from goodall's fixed lists."
    if recorded == 0 and not holds_persons_words and records_carried == 0:
        rest = "It holds only times, durations and words from goodall's fixed lists."
    terminal.show_paragraph(
        f"{rest} Those can still show when and how long you were at work. Read README.md and timeline.json in that "
        "folder before you share them. Nothing was sent anywhere."
    )
    terminal.show_warnings(result.warnings)

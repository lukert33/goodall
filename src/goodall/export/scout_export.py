"""`goodall export scout`: build an Inspect Scout database of this eval's records.

Called by goodall.command_line.cli. It finds the eval through local settings, checks where
the database is to go, gathers goodall's own additions
(goodall.export.scout_additions), and has goodall.export.scout_database run Scout's
importer and write the database. It then tells the person where the database
is and how to open it, or what to do next.

Design decisions a reader would otherwise reverse-engineer:

- The database is derived data (ADR 0003): every export builds it afresh
  from the raw records and the record repo. It is built in a new folder
  beside the destination and swapped in only when complete, so a failed
  export leaves the last good database in place. Scout never overwrites a
  transcript it already holds, so adding to an old database is never right.
- Replacing a folder means deleting it, so goodall replaces only a folder it
  made itself, which it knows by the `goodall-export.json` file it leaves in
  it. Any other folder that is not empty is refused.
- The default destination is `<log directory>/exports/scout`: beside the
  raw records it is made from, private to this Mac. Inside the log
  directory an export may go only in `exports/`: every other folder there
  holds goodall's records, where a reader would take it for one (ADR 0015).
- inspect-ai and inspect-scout are the optional `scout` extra. This module
  imports goodall.export.scout_database, which needs them, only inside
  `run_export_scout`, so `goodall` loads and every other command runs
  without the extra, and a missing extra is a failure with the command that
  installs it (AGENTS.md invariant 8).
- `--redact` builds a second database, never the same folder as the
  unredacted one: `<log directory>/exports/scout-redacted` by default. It
  is built the same way and then passed through redaction policy version 0
  (goodall.export.redaction) before it is written. The raw records and
  the unredacted database are only read. An unredacted export refuses to
  replace a redacted database, so a folder a person believes is redacted
  cannot become unredacted because the option was left off once.
- The person's term list is `redaction-terms.txt` in the record repo: it
  is theirs, written on purpose, and belongs to this eval (ADR 0017). A
  term list that is there and cannot be read stops the export, because
  exporting without it would leave in what the person asked to have taken
  out. No term list at all is allowed, and the output says where one goes.
- Nothing redaction found is ever printed: counts only.
- The record of sessions whose words were given to an agent
  (goodall.export.sessions_given, ADR 0048) is read before anything is
  built, and the export puts a note in place of those words. A record that
  cannot be read whole stops the export, plain or redacted, and nothing is
  written: going on without it could put words that were given into the
  export. The record cannot be rebuilt, so the failure never suggests
  deleting it. A copied transcript that cannot be read stops the export
  the same way (TranscriptUnreadable), for the same reason.
- Telemetry is not exported yet: Scout's claude_code importer reads
  transcripts only, and goodall's telemetry files have no mapping to Inspect
  events decided. Whatever later maps them drops the attributes that
  identify the person or account (`user.email`, `user.account_uuid`,
  `organization.id`); tests/export/test_export_scout.py holds that.
"""

import importlib
import json
import shlex
import shutil
import sqlite3
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import goodall
from goodall.attribution import timeline
from goodall.attribution.timeline_entries import IN_LOG_DIRECTORY, SOURCE_GOODALL
from goodall.capture.claude_family import TRANSCRIPTS_FOLDER_NAME
from goodall.core import exit_codes
from goodall.core.derived_folders import (
    DEFAULT_EXPORT_FOLDER,
    DEFAULT_REDACTED_EXPORT_FOLDER,
    EXPORT_MARKER_FILE_NAME,
)
from goodall.core.eval_config import read_eval_config
from goodall.core.eval_finder import find_settings_with_record_repo
from goodall.core.folders import describe_folder_problem, where_goodall_looked
from goodall.core.local_settings import LocalSettings
from goodall.core.terminal import Failure, Terminal
from goodall.export.analysis_layer_reading import SKIPPED_JUDGMENTAL
from goodall.export.evidence_header import (
    EVIDENCE_HEADER_RULES_VERSION,
    EvidenceHeader,
    ExportFacts,
    HeaderEntry,
    IncidentReport,
    build_evidence_header,
    read_incident_file,
)
from goodall.export.metadata_export import session_key_of
from goodall.export.redaction import (
    CARD_NUMBERS,
    EMAILS,
    EMBEDDED_DATA,
    HOME_FOLDERS,
    IP_ADDRESSES,
    KNOWN_FORMAT,
    NAMED_LIKE_A_SECRET,
    PHONE_NUMBERS,
    RANDOM_LOOKING,
    REDACTION_POLICY_VERSION,
    SECRETS,
    TERM_LIST_FILE_NAME,
    TERMS,
    URLS,
    RedactionBrokeATranscript,
    Redactor,
    read_term_list,
)
from goodall.export.scout_additions import TranscriptUnreadable, gather_additions, rules_versions
from goodall.export.sessions_given import SessionsGivenTooNew, read_sessions_given, sessions_given_file

# Where the database goes unless --output says otherwise, inside the log directory
# (DEFAULT_EXPORT_FOLDER, in goodall.core.derived_folders).

# The file goodall leaves in every database it builds (EXPORT_MARKER_FILE_NAME, in
# goodall.core.derived_folders), so it knows which
# folders it may replace. It also says what built the database.

# The suffix of the folder a new database is built in, beside the destination.
BUILDING_SUFFIX = ".goodall-building"

# Commands that install the optional extra: from the copy of goodall it was
# installed from, as a command, or into a development copy.
INSTALL_EXTRA_COMMANDS = ("uv tool install --reinstall '.[scout]'", "uv sync --extra scout")


# The command that builds the redacted database, for messages.
REDACT_COMMAND = "goodall export scout --redact"


@dataclass
class RedactionSummary:
    """What redaction did in one export: counts only, never anything it found."""

    policy_version: str
    term_list: Path
    term_list_found: bool
    terms: int
    replacements: dict[str, int]
    secrets_by_kind: dict[str, int]
    distinct_values: dict[str, int]

    def as_json(self) -> dict[str, object]:
        term_list = None
        if self.term_list_found:
            term_list = str(self.term_list)
        return {
            "policy_version": self.policy_version,
            "term_list": term_list,
            "terms": self.terms,
            "replacements": self.replacements,
            "secrets_by_kind": self.secrets_by_kind,
            "distinct_values": self.distinct_values,
        }


@dataclass
class ExportResult:
    """What one run of `goodall export scout` did, for both text and JSON output."""

    database: Path | None = None
    transcripts: dict[str, int] = field(default_factory=dict)
    records: dict[str, int] = field(default_factory=dict)
    events_added: dict[str, int] = field(default_factory=dict)
    versions: dict[str, str] = field(default_factory=dict)
    analysis_layers: list[dict[str, Any]] = field(default_factory=list)
    analysis_layers_skipped: list[dict[str, str]] = field(default_factory=list)
    redaction: RedactionSummary | None = None
    evidence: EvidenceHeader | None = None
    warnings: list[Failure] = field(default_factory=list)
    failures: list[Failure] = field(default_factory=list)


# The file in the export's folder that holds the evidence header.
EVIDENCE_FILE_NAME = "EVIDENCE.md"


def run_export_scout(
    terminal: Terminal, output: Path | None, as_json: bool, redact: bool = False, incident: Path | None = None
) -> int:
    """Run `goodall export scout`, show the result, and return the exit code."""
    result = export_scout(output, redact, incident)
    show_result(terminal, result, as_json)
    if result.failures:
        return exit_codes.ERROR
    return exit_codes.SUCCESS


def export_scout(output: Path | None, redact: bool = False, incident: Path | None = None) -> ExportResult:
    """Build the database and say what happened. Never raises for a problem a person can fix.

    With `redact`, the database built is the redacted one, in its own
    folder; the unredacted one is neither built nor touched. `incident` is
    the person's incident file, read for the evidence header
    (goodall.export.evidence_header), which goes in EVIDENCE.md beside the
    database and first in the summary.
    """
    result = ExportResult()
    report: IncidentReport | None = None
    if incident is not None:
        report_or_failure = read_incident_file(Path(incident).expanduser())
        if isinstance(report_or_failure, Failure):
            result.failures.append(report_or_failure)
            return result
        report = report_or_failure
    settings_reading = find_settings_with_record_repo()
    if isinstance(settings_reading, list):
        result.failures.extend(settings_reading)
        return result
    settings = settings_reading

    log_directory_problem = describe_folder_problem(settings.log_directory.path, needs_writing=False)
    if log_directory_problem is not None:
        result.failures.append(log_directory_missing_failure(settings, log_directory_problem))
        return result
    eval_config_reading = read_eval_config(settings.record_repo.path, settings.settings_file)
    if isinstance(eval_config_reading, list):
        result.failures.extend(eval_config_reading)
        return result

    log_directory = settings.log_directory.path
    database = destination_for(output, log_directory, redact)
    destination_failure = check_destination(database, log_directory, redact)
    if destination_failure is not None:
        result.failures.append(destination_failure)
        return result

    redactor: Redactor | None = None
    term_list = settings.record_repo.path / TERM_LIST_FILE_NAME
    terms: list[str] = []
    if redact:
        try:
            terms = read_term_list(term_list)
        except (OSError, UnicodeDecodeError):
            result.failures.append(term_list_unreadable_failure(term_list))
            return result
        redactor = Redactor(terms)
    # The person's words in the evidence header pass the same rules, and
    # the term list too when there is one, in an unredacted export as well.
    header_redactor = redactor
    if header_redactor is None:
        try:
            header_redactor = Redactor(read_term_list(term_list))
        except (OSError, UnicodeDecodeError):
            header_redactor = Redactor([])

    try:
        scout_database: Any = importlib.import_module("goodall.export.scout_database")
    except ImportError:
        result.failures.append(scout_extra_missing_failure())
        return result

    try:
        sessions_given = read_sessions_given(log_directory)
    except SessionsGivenTooNew as too_new:
        result.failures.append(sessions_given_too_new_failure(str(too_new)))
        return result
    except OSError as reading_error:
        result.failures.append(sessions_given_unreadable_failure(log_directory, describe_os_error(reading_error)))
        return result
    if sessions_given.problems:
        result.failures.append(sessions_given_unreadable_failure(log_directory, " ".join(sessions_given.problems)))
        return result

    try:
        additions = gather_additions(
            settings.record_repo.path, log_directory, eval_config_reading.name, sessions_given.sessions
        )
    except TranscriptUnreadable as unreadable:
        result.failures.append(transcript_unreadable_failure(describe_os_error(unreadable.reading_error)))
        return result
    result.warnings.extend(additions.warnings)
    built_at = datetime.now(UTC)
    evidence = evidence_header_for(
        report, settings.record_repo.path, log_directory, redact, additions.rules_versions, built_at, header_redactor
    )
    result.warnings.extend(evidence.warnings)
    building = database.parent / (database.name + BUILDING_SUFFIX)
    try:
        if building.exists():
            shutil.rmtree(building)
        summary = scout_database.build_database(log_directory / TRANSCRIPTS_FOLDER_NAME, building, additions, redactor)
        versions = scout_database.package_versions()
        redaction_policy_version = None
        if redactor is not None:
            redaction_policy_version = REDACTION_POLICY_VERSION
        write_marker(
            building,
            additions.rules_versions,
            versions,
            additions.analysis_layers.stamp(),
            redaction_policy_version,
        )
        (building / EVIDENCE_FILE_NAME).write_text(evidence_markdown(evidence), encoding="utf-8")
        if database.exists():
            shutil.rmtree(database)
        building.rename(database)
    except OSError as folder_error:
        shutil.rmtree(building, ignore_errors=True)
        result.failures.append(database_not_written_failure(database, folder_error))
        return result
    except RedactionBrokeATranscript:
        shutil.rmtree(building, ignore_errors=True)
        result.failures.append(redaction_broke_a_transcript_failure(term_list))
        return result
    except Exception as import_error:
        # Scout's importer can fail on a transcript in a shape it does not
        # know. The error's own message may quote the transcript, so only
        # its type is shown.
        shutil.rmtree(building, ignore_errors=True)
        result.failures.append(scout_import_failed_failure(type(import_error).__name__))
        return result

    result.database = database
    result.evidence = evidence
    result.transcripts = {
        "claude_code": summary.claude_code_transcripts,
        "work_blocks": summary.work_block_transcripts,
        "outside_work_blocks": summary.outside_work_blocks_transcripts,
    }
    result.records = additions.record_counts
    result.events_added = summary.events_added
    result.versions = versions
    result.analysis_layers = additions.analysis_layers.stamp()
    result.analysis_layers_skipped = additions.analysis_layers.skipped_as_json()
    if redactor is not None:
        result.redaction = RedactionSummary(
            policy_version=REDACTION_POLICY_VERSION,
            term_list=term_list,
            term_list_found=term_list.exists(),
            terms=len(terms),
            replacements=redactor.replacement_counts(),
            secrets_by_kind=redactor.secret_counts_by_kind(),
            distinct_values=redactor.distinct_counts(),
        )
    return result


def evidence_header_for(
    report: IncidentReport | None,
    record_repo: Path,
    log_directory: Path,
    redact: bool,
    rules_versions_of_additions: dict[str, str],
    built_at: datetime,
    redactor: Redactor,
) -> EvidenceHeader:
    """The evidence header for this export, from the eval's timeline, built again first when it is not current.

    Sessions are numbered `session-1`, ... in the order of their first
    entry, as the metadata export numbers them. A Scout database names
    sessions by their own ids, so these names are the header's alone, and
    no project is named: a transcript holds its own folder's name.
    When the timeline cannot be built or read, the header is built from no
    entries, and every part that needs one says so.
    """
    timeline_file = timeline.timeline_file_in(log_directory)
    entries = []
    if not timeline.is_current(timeline_file):
        timeline.build_timeline(log_directory, record_repo, built_at)
    try:
        entries = timeline.read_entries_overlapping(
            timeline_file, datetime(1970, 1, 1, tzinfo=UTC), datetime(9000, 1, 1, tzinfo=UTC)
        )
    except sqlite3.Error:
        entries = []
    session_names: dict[object, str] = {}
    header_entries = []
    for entry in entries:
        if entry.source == SOURCE_GOODALL:
            continue
        session_name = None
        session_key = session_key_of(entry)
        if session_key is not None:
            if session_key not in session_names:
                session_names[session_key] = f"session-{len(session_names) + 1}"
            session_name = session_names[session_key]
        header_entries.append(HeaderEntry(entry, session_name, None))

    sharing_level = "full text, not redacted"
    left_out = [
        "Left out: the words of the person's notes.",
        "Every prompt, reply and tool output is in it in full; nothing in it is redacted.",
    ]
    if redact:
        sharing_level = "redacted"
        left_out = [
            "Left out: the words of the person's notes, and embedded files.",
            f"Text matching redaction policy version {REDACTION_POLICY_VERSION} was replaced by placeholders. It "
            "matches patterns only, and misses names not in the term list and what only the context reveals.",
        ]
    rule_versions = dict(rules_versions_of_additions)
    rule_versions["evidence_header_rules_version"] = EVIDENCE_HEADER_RULES_VERSION
    rule_versions["redaction_policy_version"] = REDACTION_POLICY_VERSION
    facts = ExportFacts(
        sharing_level=sharing_level,
        holds_agent_text=True,
        counts=[("timeline entries", len(header_entries)), ("sessions", len(session_names))],
        left_out=left_out,
        redaction_policy_version=REDACTION_POLICY_VERSION,
        goodall_version=goodall.__version__,
        rule_versions=rule_versions,
        built_at=built_at,
    )
    return build_evidence_header(report, header_entries, facts, redactor, {IN_LOG_DIRECTORY: [log_directory]})


def evidence_markdown(evidence: EvidenceHeader) -> str:
    """EVIDENCE.md: the evidence header, under a title that says what it is about."""
    return "# Evidence: a goodall Scout export\n\n" + evidence.as_markdown().replace("## Evidence\n\n", "", 1)


def destination_for(output: Path | None, log_directory: Path, redact: bool = False) -> Path:
    """The folder the database goes in: --output as given, or the default in the log directory.

    The redacted database has a default of its own, so it never replaces
    the unredacted one unless a person points --output there.
    """
    if output is not None:
        return Path(output).expanduser().absolute()
    if redact:
        return log_directory / DEFAULT_REDACTED_EXPORT_FOLDER
    return log_directory / DEFAULT_EXPORT_FOLDER


def check_destination(database: Path, log_directory: Path, redact: bool = False) -> Failure | None:
    """Refuse a destination among goodall's records, a folder goodall did not make, or a redacted
    database when this export is not redacted.

    Inside the log directory an export may go only in `exports/`. The rule
    names the one folder allowed rather than the folders refused, because
    capture keeps adding folders of raw copies (claude-config/, codex/,
    activitywatch/, ...) and a list of refused names fell behind them.
    """
    resolved = database.resolve()
    resolved_log_directory = log_directory.resolve()
    if resolved == resolved_log_directory:
        return export_folder_inside_raw_records_failure(database, None)
    if resolved_log_directory in resolved.parents:
        exports_folder = (log_directory / DEFAULT_EXPORT_FOLDER.parts[0]).resolve()
        if exports_folder not in resolved.parents:
            folder_name = resolved.relative_to(resolved_log_directory).parts[0]
            return export_folder_inside_raw_records_failure(database, folder_name)
    if not database.exists():
        return None
    if not database.is_dir():
        return export_folder_not_goodalls_failure(database, "is a file")
    if (database / EXPORT_MARKER_FILE_NAME).is_file():
        if not redact and holds_a_redacted_database(database):
            return export_folder_is_redacted_failure(database)
        return None
    if any(database.iterdir()):
        return export_folder_not_goodalls_failure(database, "already holds files goodall did not put there")
    return None


def holds_a_redacted_database(database: Path) -> bool:
    """True when the marker goodall left in `database` says a redaction policy was applied.

    A marker that cannot be read, or one from before redaction existed, is
    an unredacted database's.
    """
    try:
        marker = json.loads((database / EXPORT_MARKER_FILE_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(marker, dict):
        return False
    return marker.get("redaction_policy_version") is not None


def write_marker(
    database: Path,
    versions_of_rules: dict[str, str],
    versions_of_packages: dict[str, str],
    analysis_layers: list[dict[str, Any]],
    redaction_policy_version: str | None,
) -> None:
    """Leave the file that says goodall built this database, and with which rules, packages and analysis layers.

    `analysis_layers` is the stamp of every factual analysis layer the
    database carries (ADR 0017), empty when none has been built.
    `redaction_policy_version` is None for an unredacted database, and is
    always written, so the file says outright which of the two it is in
    (ADR 0017).
    """
    built_by = "goodall export scout"
    if redaction_policy_version is not None:
        built_by = REDACT_COMMAND
    marker = {
        "built_by": built_by,
        "built_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "redaction_policy_version": redaction_policy_version,
        "rules_versions": versions_of_rules,
        "versions": versions_of_packages,
        "analysis_layers": analysis_layers,
        "note": "Derived data: goodall export scout deletes and rebuilds this folder each time.",
    }
    (database / EXPORT_MARKER_FILE_NAME).write_text(json.dumps(marker, indent=2) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# Failures
# ---------------------------------------------------------------------------


def scout_extra_missing_failure() -> Failure:
    """The failure for an install of goodall without the optional scout extra."""
    return Failure(
        kind="scout_extra_missing",
        what_happened=(
            "goodall export scout needs inspect-ai and inspect-scout, which are not installed. Nothing was exported."
        ),
        why=(
            "They are an optional part of goodall, the scout extra, because they bring about 95 packages that "
            "recording an eval does not need."
        ),
        what_to_do_next=(
            "Install goodall again with its scout extra: in the copy of goodall you installed from, run the first "
            "command below; in a copy you develop goodall in, run the second. Then run goodall export scout again."
        ),
        commands_to_try=INSTALL_EXTRA_COMMANDS,
    )


def log_directory_missing_failure(settings: LocalSettings, problem: str) -> Failure:
    """The failure for a log directory the export cannot read."""
    return Failure(
        kind="log_directory_unreachable",
        what_happened=(
            f"The log directory {settings.log_directory.as_written} {problem}, so there is nothing to export."
            + where_goodall_looked(settings.log_directory)
        ),
        why="The export reads the Claude Code transcripts goodall copied into the log directory.",
        what_to_do_next=(
            "If the log directory is on an external drive, connect it. Otherwise correct log_directory in "
            f"{settings.settings_file}. Then run goodall export scout again."
        ),
    )


def export_folder_inside_raw_records_failure(database: Path, folder_name: str | None) -> Failure:
    """The failure for a destination in the log directory, outside its exports/ folder.

    `folder_name` is the log directory's folder the destination is in, or None
    when the destination is the log directory itself.
    """
    if folder_name is None:
        where = "it is the log directory itself"
    else:
        where = f"it is inside {folder_name}/ in the log directory"
    return Failure(
        kind="export_folder_inside_raw_records",
        what_happened=f"goodall did not export to {database}, because {where}. Nothing was changed.",
        why=(
            "The log directory holds goodall's records, many of them raw copies kept exactly as they were made, "
            "and a reader of those folders would take anything else there for a record. Inside the log directory "
            "an export goes only in exports/."
        ),
        what_to_do_next=(
            "Choose a folder inside exports/ in the log directory, or outside the log directory, with --output, "
            "or leave --output out to use the default."
        ),
    )


def export_folder_not_goodalls_failure(database: Path, problem: str) -> Failure:
    """The failure for a destination goodall would have to delete something it did not make to use."""
    return Failure(
        kind="export_folder_not_goodalls",
        what_happened=f"goodall did not export to {database}, because it {problem}. Nothing was changed.",
        why=(
            "Each export replaces the whole database folder, and goodall replaces only a folder it made itself, "
            f"which it knows by the {EXPORT_MARKER_FILE_NAME} file it leaves inside."
        ),
        what_to_do_next="Choose a new or empty folder with --output, then run goodall export scout again.",
    )


def export_folder_is_redacted_failure(database: Path) -> Failure:
    """The failure for an unredacted export aimed at a folder that holds a redacted database."""
    return Failure(
        kind="export_folder_is_redacted",
        what_happened=(
            f"goodall did not export to {database}, because it holds a redacted database and this export is "
            "not redacted. Nothing was changed."
        ),
        why=(
            "Each export replaces the whole database folder. Replacing a redacted database with an unredacted "
            "one would leave full text where you expect placeholders."
        ),
        what_to_do_next=(
            "To rebuild the redacted database, run the export again with --redact. To build an unredacted one, "
            "choose another folder with --output, or leave --output out to use the default."
        ),
    )


def term_list_unreadable_failure(term_list: Path) -> Failure:
    """The failure for a term list that is there and cannot be read as text."""
    return Failure(
        kind="term_list_unreadable",
        what_happened=f"goodall could not read your term list, {term_list}, as text. Nothing was exported.",
        why=(
            "A redacted export replaces every term in that file. Exporting without it would leave in the terms "
            "you asked to have replaced."
        ),
        what_to_do_next=(
            "Save the file as plain text (UTF-8) with one term per line, and make sure this macOS user account "
            f"can read it. Then run {REDACT_COMMAND} again."
        ),
    )


def sessions_given_too_new_failure(problem: str) -> Failure:
    """The failure for a record of sessions given that this goodall is too old to read."""
    return Failure(
        kind="sessions_given_too_new",
        what_happened=(
            "goodall did not export, because it could not read the record of sessions whose words were given to "
            f"an agent: {problem} Nothing was exported."
        ),
        why=(
            "The export puts a note in place of words that were given to an agent at your request. Without "
            "reading every line of that record, goodall cannot tell which words those are."
        ),
        what_to_do_next="Update goodall, then run goodall export scout again.",
    )


def sessions_given_unreadable_failure(log_directory: Path, problem: str) -> Failure:
    """The failure for a record of sessions given that cannot be read whole."""
    return Failure(
        kind="sessions_given_unreadable",
        what_happened=(
            "goodall did not export, because it could not read the record of sessions whose words were given to "
            f"an agent: {problem} Nothing was exported."
        ),
        why=(
            "The export puts a note in place of words that were given to an agent at your request. Without "
            "reading every line of that record, goodall cannot tell which words those are."
        ),
        what_to_do_next=(
            f"Leave {sessions_given_file(log_directory)} as it is: goodall cannot rebuild it. If it cannot be "
            "opened, make sure this macOS user account can read it and run goodall export scout again. "
            "Otherwise, report it to whoever looks after goodall, naming the file and line above."
        ),
    )


def transcript_unreadable_failure(problem: str) -> Failure:
    """The failure for a copied transcript that could not be read."""
    return Failure(
        kind="transcript_unreadable",
        what_happened=(
            f"goodall did not export, because it could not read a copied transcript: {problem} Nothing was exported."
        ),
        why=(
            "The export is built from every copied transcript. Leaving one out would export a session in part, "
            "and could let in words that were given to an agent at your request."
        ),
        what_to_do_next=(
            "Leave the file as it is, since it is goodall's copy of the transcript, and make sure this macOS user "
            "account can read it. Then run goodall export scout again."
        ),
    )


def describe_os_error(reading_error: OSError) -> str:
    """Why a file could not be read, in words, for a failure's message."""
    reason = reading_error.strerror or type(reading_error).__name__
    if reading_error.filename is not None:
        return f"{reading_error.filename}: {reason}."
    return f"{reason}."


def database_not_written_failure(database: Path, folder_error: OSError) -> Failure:
    """The failure for a database folder that could not be written."""
    reason = folder_error.strerror or type(folder_error).__name__
    return Failure(
        kind="database_not_written",
        what_happened=(
            f"goodall could not write the database to {database}: {reason}. The last export, if any, is unchanged."
        ),
        why="The database is built in a folder beside the destination and then moved into place.",
        what_to_do_next=(
            f"Make sure this macOS user account can write to {database.parent}, or choose another folder with "
            "--output. Then run goodall export scout again."
        ),
    )


def redaction_broke_a_transcript_failure(term_list: Path) -> Failure:
    """The failure for a redacted transcript that Inspect's format refuses."""
    return Failure(
        kind="redaction_broke_a_transcript",
        what_happened=(
            "Redacting changed a transcript into one Inspect Scout refuses, so nothing was exported. "
            "The last redacted export, if any, is unchanged."
        ),
        why=(
            "A redaction rule, most likely a term in your term list, replaced part of a word that Inspect's "
            "format needs exactly as it is, such as a message's role or an event's kind."
        ),
        what_to_do_next=(
            f"Look in {term_list} for a short term that can occur inside such a word (like 'ser' inside 'user'), "
            f"write it out more fully, and run {REDACT_COMMAND} again. If no term explains it, report it to "
            "whoever looks after goodall."
        ),
    )


def scout_import_failed_failure(error_type: str) -> Failure:
    """The failure for an error inside Scout's importer or database."""
    return Failure(
        kind="scout_import_failed",
        what_happened=(
            f"Inspect Scout stopped with an error ({error_type}) while building the database. Nothing was exported."
        ),
        why=(
            "Scout's importer reads Claude Code's transcript format, which changes between Claude Code versions, "
            "so a newer transcript can hold something it does not know yet."
        ),
        what_to_do_next=(
            "Check for a newer goodall, which may pin a newer inspect-scout, and run goodall export scout again. "
            "If it still fails, report it to whoever looks after goodall, with the error's name above."
        ),
    )


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------


def show_result(terminal: Terminal, result: ExportResult, as_json: bool) -> None:
    """Show `result` as text, or as one JSON document whose keys are always the same."""
    if as_json:
        warning_documents = []
        for warning in result.warnings:
            warning_documents.append(warning.as_json())
        failure_documents = []
        for failure in result.failures:
            failure_documents.append(failure.as_json())
        database = None
        if result.database is not None:
            database = str(result.database)
        redaction_document = None
        if result.redaction is not None:
            redaction_document = result.redaction.as_json()
        evidence_document = None
        if result.evidence is not None:
            evidence_document = result.evidence.as_json()
        terminal.write_json(
            {
                "exported": result.database is not None,
                "database": database,
                "transcripts": result.transcripts,
                "records": result.records,
                "events_added": result.events_added,
                "rules_versions": rules_versions(),
                "versions": result.versions,
                "analysis_layers": result.analysis_layers,
                "analysis_layers_skipped": result.analysis_layers_skipped,
                "redaction": redaction_document,
                "evidence": evidence_document,
                "warnings": warning_documents,
                "failures": failure_documents,
            }
        )
        return
    if result.database is None:
        terminal.show_failures(result.failures)
        return
    if result.evidence is not None:
        terminal.show_paragraph("Evidence")
        terminal.show_facts(result.evidence.parts)
    kind_of_database = "an Inspect Scout database"
    if result.redaction is not None:
        kind_of_database = "a redacted Inspect Scout database"
    terminal.show_paragraph(f"Exported this eval to {kind_of_database} in {result.database}.")
    terminal.show_facts(
        [
            ("Claude Code transcripts", str(result.transcripts["claude_code"])),
            ("Work blocks", str(result.records["work_blocks"])),
            ("Notes", str(result.records["notes"])),
            ("Events goodall added", describe_events(result.events_added)),
            ("Analysis layers", describe_analysis_layers(result.analysis_layers)),
        ]
    )
    for skipped in result.analysis_layers_skipped:
        terminal.show_paragraph(describe_skipped_layer(skipped))
    if result.redaction is None:
        terminal.show_paragraph(
            "The database holds the full text of your Claude Code conversations: prompts, replies and what tools "
            "returned. Nothing in it is redacted; goodall left out only the words of your notes. The database "
            "stays where it is until you send it somewhere. Sharing it is your choice, so look through it first. "
            f"To build a second database with text that matches known patterns replaced, run {REDACT_COMMAND}."
        )
    else:
        show_redaction(terminal, result.redaction)
    terminal.show_paragraph(
        "It is derived from the raw records and the record repo; running goodall export scout again rebuilds it. "
        "To look through it in Scout's viewer:"
    )
    terminal.show_commands((f"scout view -T {shlex.quote(str(result.database))}",))
    terminal.show_warnings(result.warnings)


def show_redaction(terminal: Terminal, redaction: RedactionSummary) -> None:
    """Say what redaction replaced, in counts, and plainly what it does not find."""
    terminal.show_paragraph(
        f"Goodall replaced text that matches redaction policy version {redaction.policy_version} with "
        "placeholders such as [EMAIL_1]. The same value has the same placeholder everywhere in this database. "
        "Replacements made, by rule:"
    )
    replacements = redaction.replacements
    distinct = redaction.distinct_values
    by_kind = redaction.secrets_by_kind
    terminal.show_facts(
        [
            (
                "Secrets",
                f"{replacements[SECRETS]} ({by_kind[KNOWN_FORMAT]} in a known key format, "
                f"{by_kind[NAMED_LIKE_A_SECRET]} named like a secret, {by_kind[RANDOM_LOOKING]} long runs of "
                "letters and digits, which include commit ids and session ids)",
            ),
            ("Email addresses", with_distinct(replacements[EMAILS], distinct[EMAILS])),
            ("Phone numbers", with_distinct(replacements[PHONE_NUMBERS], distinct[PHONE_NUMBERS])),
            ("Card numbers", with_distinct(replacements[CARD_NUMBERS], distinct[CARD_NUMBERS])),
            ("IP addresses", with_distinct(replacements[IP_ADDRESSES], distinct[IP_ADDRESSES])),
            ("URLs", f"{replacements[URLS]} (host kept, path and query replaced)"),
            ("Home folders", f"{replacements[HOME_FOLDERS]} (user name replaced)"),
            ("Terms from your list", with_distinct(replacements[TERMS], distinct[TERMS])),
            ("Embedded files", f"{replacements[EMBEDDED_DATA]} (images and other attached data, taken out whole)"),
        ]
    )
    if redaction.term_list_found:
        terminal.show_paragraph(f"Your term list, {redaction.term_list}, holds {redaction.terms} terms.")
    else:
        terminal.show_paragraph(
            f"There is no term list at {redaction.term_list}, so no names were replaced. To have the names of "
            "people, customers and projects replaced, write them in that file, one per line, and run "
            f"{REDACT_COMMAND} again."
        )
    terminal.show_paragraph(
        f"Version {redaction.policy_version} matches patterns only. It misses names of people, companies and "
        "projects that are not in your term list, and anything private that only the context reveals. It can "
        "also miss a secret, a phone number or an address written in a shape it has no pattern for. The words "
        "of your notes are left out. Read it before you share it: the database stays where it is until you send "
        "it somewhere. The raw records and the unredacted database are unchanged."
    )


def with_distinct(replacements: int, distinct: int) -> str:
    """A count of replacements, with how many different values they were."""
    return f"{replacements} ({distinct} different)"


def describe_events(events_added: dict[str, int]) -> str:
    """Say how many events of each type goodall added, in words."""
    return (
        f"{events_added['approval']} approval, {events_added['info']} info, {events_added['input']} input, "
        f"{events_added['interrupt']} interrupt"
    )


def describe_analysis_layers(analysis_layers: list[dict[str, Any]]) -> str:
    """Name the analysis layers the database carries, with their rules versions, or say there are none."""
    if not analysis_layers:
        return "none built"
    names = []
    for layer in analysis_layers:
        names.append(f"{layer['layer']} (rules version {layer['rules_version']})")
    return ", ".join(names)


def describe_skipped_layer(skipped: dict[str, str]) -> str:
    """Say why an analysis layer found in the log directory is not in the database."""
    name = skipped["layer"]
    if skipped["reason"] == SKIPPED_JUDGMENTAL:
        return (
            f"The analysis layer {name} is judgmental, so the database does not carry it: whether a judgmental "
            "layer may be exported has not been decided yet. Its runs stay where they are."
        )
    return (
        f"The analysis layer {name} could not be read, so the database does not carry it. The warning below says more."
    )

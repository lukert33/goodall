"""`goodall logs`: browse this eval's work blocks and raw records on this Mac, changing nothing.

Called by `cli.main` in three forms:

- `goodall logs` lists the eval's work blocks, newest first: who, which
  workstream they count towards (work block fixes applied, ADR 0014), when
  they started and ended, and how many raw records of each kind exist for
  each, with its notes and marked mistakes. A work block deleted with
  `goodall delete` is listed as deleted, with when.
- `goodall logs <work block id>` shows one: its record, its fixes, notes
  and mistakes, and the path of each raw record of it in the log directory,
  with its line count and whether goodall could read and parse it. Never
  what is in it.
- `goodall logs --raw <path>` prints one file in the log directory byte for
  byte, through the terminal module (goodall.core.terminal).

The first two take `--json`. Their documents always have the same keys
(`list_document`, `detail_document`), with null and empty values when goodall
could not find the eval.

Why it lives in capture/: what it reads, and checks is intact, is what
capture wrote (work blocks, agent session copies, telemetry and its receipt
log). It reuses capture's own readers for each, so a work block's agent
sessions here are the ones `goodall delete` would delete, found by the same
rule (goodall.capture.work_block_deletion).

Rules this module keeps, and why:

- Strictly read-only. It runs no program, makes no network call, and writes
  nothing anywhere, not even goodall's own bookkeeping. So it is never
  handed the runner, and it finds the eval with `find_eval_to_read`, which,
  unlike `find_eval_for_work_blocks`, does not need a log directory it can
  write in: a read-only copy of an eval, or a drive mounted read-only, can
  be browsed.
- It settles nothing. `goodall status` closes a work block nobody stopped,
  and writes a record left waiting in the log directory into the record
  repo; `goodall logs` shows such a work block as `overdue` or `waiting`
  and says that `goodall status` settles it.
- Nothing read from a raw record, or from a note or a mistake, is shown
  except by `--raw`, which prints exactly one file the person named.
- What goodall cannot read is a warning with a next step, and the rest is
  still shown, with exit 0. An id that names no work block exits 1. A
  malformed id, and every wrong use of `--raw`, is a usage error, exit 2.
- Anything typed that has not passed a check is never repeated back, in
  case something private was pasted: a malformed id, and every `--raw`
  path. A path is refused when it leads outside the log directory, through
  `..` or a symbolic link alike, because `--raw` is for raw records, not a
  way to print any file this account can read.

Decisions a reader would otherwise reverse-engineer (PROVISIONAL):

- The work blocks listed are every contributor's in the record repo, plus
  this account's waiting records and its running work block, read from
  the log directory. Ids start with the UTC moment a work block started,
  so sorting by id puts the newest first, deleted work blocks included,
  whose records no longer say when they ran.
- A file's line count is its number of lines, the last one counted even
  without a line break. A `.jsonl` file is `unparseable` when any line is
  not JSON, and a `.json` file when it is not JSON as a whole; any other
  file (a file-edit backup, a database) is `readable` when it can be read
  through. `unreadable` is a file goodall could not open or read.
"""

import dataclasses
import errno
import json
import os
import shlex
import stat
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from goodall.capture import agent_session_copies, records, telemetry_capture, telemetry_receipts, work_blocks
from goodall.capture.fixblock import read_work_block_fixes, sorted_json_files
from goodall.capture.mistake_command import failures_as_json, read_mistake_file
from goodall.capture.source_applications import AgentSession, AppFamily, reading_each_record_file_once
from goodall.capture.verbatim_copies import describe_error
from goodall.capture.work_block_commands import Clock, describe_duration, describe_moment
from goodall.capture.work_block_deletion import ids_named_in_record
from goodall.core import exit_codes
from goodall.core.eval_config import EvalForThisAccount, read_eval_for_this_account
from goodall.core.eval_finder import find_settings_with_record_repo
from goodall.core.folders import describe_folder_problem, where_goodall_looked
from goodall.core.local_settings import LocalSettings
from goodall.core.terminal import Failure, Terminal

# What a listed work block is, one fixed word each, as `state` in --json.
ACTIVE = "active"  # recording now
OVERDUE = "overdue"  # nobody stopped it, and it has been idle past work_blocks.IDLE_LIMIT
PAST_TIME_LIMIT = "past_time_limit"  # it has reached its time limit's deadline, and nobody has settled it yet
WAITING = "waiting"  # ended, and its record is still in the log directory, not yet in the record repo
ENDED = "ended"  # ended, and its record is in the record repo
DELETED = "deleted"  # what it captured was deleted with `goodall delete`

# Whether goodall could read a raw record, as `state` in --json.
READABLE = "readable"
UNPARSEABLE = "unparseable"
UNREADABLE = "unreadable"

# The kinds of raw record, as `kind` in --json.
AGENT_SESSION_COPY = "agent_session_copy"
TELEMETRY = "telemetry"

# How much of a file `--raw` reads and prints at a time, so a large
# transcript is never held in memory whole.
RAW_CHUNK_BYTES = 1024 * 1024


@dataclass(frozen=True)
class LogsRequest:
    """What was typed: a work block id or none, a `--raw` path or none, and whether `--json` was given."""

    work_block_id: str | None
    raw_path: str | None
    as_json: bool


@dataclass(frozen=True)
class EvalToRead:
    """This account's eval, and whether its log directory can be read; `warnings` says why when it cannot."""

    eval_for_this_account: EvalForThisAccount
    log_directory_readable: bool
    warnings: list[Failure]

    @property
    def record_repo(self) -> Path:
        return self.eval_for_this_account.local_settings.record_repo.path

    @property
    def log_directory(self) -> Path:
        return self.eval_for_this_account.local_settings.log_directory.path


@dataclass(frozen=True)
class TelemetryCounts:
    """A work block's telemetry: its lines, its receipts, and whether the two agree (None: no receipt log)."""

    line_count: int = 0
    receipt_count: int = 0
    receipts_agree: bool | None = None


@dataclass(frozen=True)
class KeptNote:
    """A note in the record repo, and its file."""

    note: records.Note
    path: Path


@dataclass(frozen=True)
class KeptMistake:
    """A marked mistake in the record repo, and its file."""

    mistake: records.Mistake
    path: Path


@dataclass
class ListedWorkBlock:
    """One work block as `goodall logs` shows it.

    `record` is its work block record, or None for a deleted work block,
    which has `deleted` instead. For a work block still running, `record`
    is its marker with the agent sessions its heartbeats named so far, and
    `last_heartbeat_at` the last moment goodall saw work in it, and
    `deadline` when its time limit ends it, None without one.
    `record_path` is the file the record was read from, or None for the
    marker. `workstream` is the effective workstream, fixes applied.
    """

    id: str
    state: str
    record: records.WorkBlockRecord | None
    deleted: records.DeletedWorkBlock | None = None
    record_path: Path | None = None
    last_heartbeat_at: datetime | None = None
    deadline: datetime | None = None
    workstream: str | None = None
    agent_sessions: dict[str, list[AgentSession]] = field(default_factory=dict)
    telemetry: TelemetryCounts = field(default_factory=TelemetryCounts)
    fixes: list[records.WorkBlockFix] = field(default_factory=list)
    notes: list[KeptNote] = field(default_factory=list)
    mistakes: list[KeptMistake] = field(default_factory=list)


@dataclass(frozen=True)
class RawFile:
    """One raw record file of a work block: where it is, its kind, its line count (None if unread), and its state."""

    path: Path
    kind: str
    line_count: int | None
    state: str


def run_logs(terminal: Terminal, clock: Clock, request: LogsRequest) -> int:
    """List the work blocks, show one, or print one raw record, and return the exit code."""
    if request.raw_path is not None:
        if request.work_block_id is not None or request.as_json:
            terminal.show_failures([raw_combined_failure()])
            return exit_codes.USAGE_ERROR
        return print_raw(terminal, request.raw_path)

    if request.work_block_id is not None and not records.RECORD_ID_PATTERN.fullmatch(request.work_block_id):
        return report_failures(terminal, request, [work_block_id_invalid_failure()], exit_codes.USAGE_ERROR)
    eval_reading = find_eval_to_read()
    if isinstance(eval_reading, list):
        return report_failures(terminal, request, eval_reading, exit_codes.ERROR)
    with reading_each_record_file_once():
        listed, warnings = read_work_blocks(eval_reading, clock(), request.work_block_id)

    if request.work_block_id is None:
        if request.as_json:
            terminal.write_json(list_document(eval_reading, listed, warnings, []))
        else:
            show_list(terminal, eval_reading, listed)
            terminal.show_warnings(warnings)
        return exit_codes.SUCCESS

    listed_by_id = {}
    for candidate in listed:
        listed_by_id[candidate.id] = candidate
    work_block = listed_by_id.get(request.work_block_id)
    if work_block is None:
        not_found = work_block_not_found_failure(request.work_block_id)
        return report_failures(terminal, request, [not_found], exit_codes.ERROR, warnings)
    raw_files = []
    if eval_reading.log_directory_readable:
        raw_files = raw_files_of(eval_reading.log_directory, work_block, warnings)
    if request.as_json:
        terminal.write_json(detail_document(eval_reading, work_block, raw_files, warnings, []))
    else:
        show_detail(terminal, eval_reading, work_block, raw_files)
        terminal.show_warnings(warnings)
    return exit_codes.SUCCESS


# ---------------------------------------------------------------------------
# Finding the eval, reading only


def find_eval_to_read() -> EvalToRead | list[Failure]:
    """Read local settings and the eval config, as `goodall status` does, but need nothing writable.

    A record repo that is not there is a failure, because the eval config is
    in it. A log directory that cannot be reached is only a warning: the
    record repo can still be listed.
    """
    settings_reading = find_settings_with_record_repo()
    if isinstance(settings_reading, list):
        return settings_reading
    settings = settings_reading
    eval_reading = read_eval_for_this_account(settings)
    if isinstance(eval_reading, list):
        return eval_reading
    warnings = []
    log_directory_problem = describe_folder_problem(settings.log_directory.path, needs_writing=False)
    # describe_folder_problem only asks that the folder is there; listing it needs read and search permission.
    if log_directory_problem is None and not os.access(settings.log_directory.path, os.R_OK | os.X_OK):
        log_directory_problem = "cannot be read by this macOS user account"
    if log_directory_problem is not None:
        warnings.append(log_directory_unreadable_failure(settings, log_directory_problem))
    return EvalToRead(eval_reading, log_directory_problem is None, warnings)


# ---------------------------------------------------------------------------
# Reading the work blocks and what each one recorded


def read_work_blocks(
    eval_to_read: EvalToRead, now: datetime, only_work_block_id: str | None = None
) -> tuple[list[ListedWorkBlock], list[Failure]]:
    """Every work block goodall knows of, newest first, with its counts, and a warning for each thing unread.

    With `only_work_block_id`, every work block is still read (its
    workstream needs every fix, and a note may name any), but agent
    sessions and telemetry are matched and counted for that one alone.
    Matching asks of every copied agent session whether it has a record
    inside each work block; run_logs wraps this in
    reading_each_record_file_once, so each record file is read once in a
    run however many work blocks there are, and the list is not slow in a
    long eval.
    """
    warnings = list(eval_to_read.warnings)
    record_repo = eval_to_read.record_repo
    log_directory = eval_to_read.log_directory
    listed: dict[str, ListedWorkBlock] = {}
    warn_about_unreadable_folders(eval_to_read, warnings)

    for record_file in sorted_json_files(record_repo / records.WORK_BLOCKS_FOLDER):
        record_or_deleted = read_record_file(record_file)
        if record_or_deleted is None:
            warnings.append(record_unreadable_failure(record_file))
        elif isinstance(record_or_deleted, records.DeletedWorkBlock):
            listed[record_or_deleted.id] = ListedWorkBlock(
                record_or_deleted.id, DELETED, None, deleted=record_or_deleted, record_path=record_file
            )
        else:
            listed[record_or_deleted.id] = ListedWorkBlock(
                record_or_deleted.id, ENDED, record_or_deleted, record_path=record_file
            )

    if eval_to_read.log_directory_readable:
        add_work_blocks_in_log_directory(listed, log_directory, now, warnings)

    work_block_records = []
    for work_block in listed.values():
        if work_block.record is not None:
            work_block_records.append(work_block.record)
    fixes = read_work_block_fixes(record_repo)
    warn_about_unparsed_fixes(record_repo, fixes, warnings)
    workstreams = records.effective_workstreams(work_block_records, fixes)
    for work_block in listed.values():
        # Every record's id is a key, because effective_workstreams starts from each record's own
        # workstream; a deleted work block has no record, so it counts towards none.
        if work_block.record is not None:
            work_block.workstream = workstreams[work_block.id]
    for fix in fixes:
        if fix.work_block_id in listed:
            listed[fix.work_block_id].fixes.append(fix)
    for kept_note in read_notes(record_repo, warnings):
        if kept_note.note.work_block_id in listed:
            listed[kept_note.note.work_block_id].notes.append(kept_note)
    for kept_mistake in read_mistakes(record_repo, warnings):
        if kept_mistake.mistake.work_block_id in listed:
            listed[kept_mistake.mistake.work_block_id].mistakes.append(kept_mistake)

    if eval_to_read.log_directory_readable:
        to_match = list(listed.values())
        if only_work_block_id is not None:
            to_match = []
            if only_work_block_id in listed:
                to_match = [listed[only_work_block_id]]
        find_agent_sessions(log_directory, to_match, now, warnings)
        for work_block in to_match:
            if work_block.state != DELETED:
                work_block.telemetry = count_telemetry(log_directory, work_block.id, warnings)

    newest_first = []
    for work_block_id in sorted(listed, reverse=True):
        newest_first.append(listed[work_block_id])
    return newest_first, warnings


def warn_about_unreadable_folders(eval_to_read: EvalToRead, warnings: list[Failure]) -> None:
    """Warn about each folder goodall reads that is there but cannot be listed.

    Listing such a folder finds nothing rather than failing, so without
    this an unreadable folder would look empty.
    """
    folders = []
    record_repo = eval_to_read.record_repo
    for folder_name in [
        records.WORK_BLOCKS_FOLDER,
        records.WORK_BLOCK_FIXES_FOLDER,
        *records.NOTE_FOLDERS,
        records.MISTAKES_FOLDER,
    ]:
        folders.append(record_repo / folder_name)
    if eval_to_read.log_directory_readable:
        log_directory = eval_to_read.log_directory
        work_block_files = work_blocks.WorkBlockFiles(log_directory)
        folders.extend(
            [work_block_files.folder, work_block_files.unrecorded_folder, work_block_files.heartbeats_folder]
        )
        folders.append(log_directory / telemetry_capture.TELEMETRY_FOLDER_NAME)
        for app_family in agent_session_copies.APP_FAMILIES:
            for folder_name in app_family.copies_folder_names:
                folders.append(log_directory / folder_name)
    for folder in folders:
        problem = describe_unreadable(folder)
        if problem is not None:
            warnings.append(folder_unreadable_failure(folder, problem))


def describe_unreadable(folder: Path) -> str | None:
    """Why `folder` cannot be listed, or None when it can, or is simply not there."""
    try:
        folder_status = os.stat(folder)
    except FileNotFoundError:
        return None
    except OSError as error:
        return describe_error(error)
    if stat.S_ISDIR(folder_status.st_mode) and not os.access(folder, os.R_OK | os.X_OK):
        return "this macOS user account cannot read it"
    return None


def warn_about_unparsed_fixes(record_repo: Path, fixes: list[records.WorkBlockFix], warnings: list[Failure]) -> None:
    """Warn about each work block fix file that read_work_block_fixes passed over because it could not read it."""
    parsed_ids = set()
    for fix in fixes:
        parsed_ids.add(fix.id)
    for fix_file in sorted_json_files(record_repo / records.WORK_BLOCK_FIXES_FOLDER):
        if fix_file.stem not in parsed_ids:
            warnings.append(record_unreadable_failure(fix_file))


def read_record_file(record_file: Path) -> records.WorkBlockRecord | records.DeletedWorkBlock | None:
    """A work block record, or a deleted work block, from its file; None when goodall cannot read it as either.

    The id inside must be the file's name, as goodall writes it. Only an
    ended work block's record is written to a file (the record repo, or the
    log directory while it waits), so one with no end is not readable as a
    record, as goodall.capture.work_block_deletion.find_work_block also decides.
    """
    try:
        text = record_file.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    if records.json_record_type(text) == records.DELETED_WORK_BLOCK_RECORD_TYPE:
        deleted = records.parse_deleted_work_block(text).record
        if deleted is None or deleted.id != record_file.stem:
            return None
        return deleted
    record = records.parse_work_block_record(text).record
    if record is None or record.id != record_file.stem or record.ended_at is None or record.end_state is None:
        return None
    return record


def add_work_blocks_in_log_directory(
    listed: dict[str, ListedWorkBlock], log_directory: Path, now: datetime, warnings: list[Failure]
) -> None:
    """Add the records waiting in the log directory and the running work block, without settling either."""
    for waiting_file in work_blocks.unrecorded_files(log_directory):
        waiting = read_record_file(waiting_file)
        if not isinstance(waiting, records.WorkBlockRecord):
            warnings.append(record_unreadable_failure(waiting_file))
            continue
        # Already in the record repo: only the waiting file's removal was interrupted.
        if waiting.id not in listed:
            listed[waiting.id] = ListedWorkBlock(waiting.id, WAITING, waiting, record_path=waiting_file)

    try:
        marker = work_blocks.read_marker(log_directory)
    except OSError as error:
        # It looks in `work-blocks/unrecorded/` too, and raises when that folder cannot be read.
        warnings.append(
            marker_unreadable_failure(work_blocks.WorkBlockFiles(log_directory).folder, describe_error(error))
        )
        return
    if isinstance(marker, work_blocks.DamagedMarker):
        warnings.append(marker_damaged_failure())
        return
    if marker is None or marker.id in listed:
        return
    state = ACTIVE
    self_ending = marker.self_ending(now)
    if self_ending is not None and self_ending.end_state == records.TIMED_OUT_END_STATE:
        state = PAST_TIME_LIMIT
    elif self_ending is not None:
        state = OVERDUE
    # The marker never changes, so the agent sessions are read from the heartbeats, as the end would.
    running_record = dataclasses.replace(
        marker.record,
        claude_session_ids=work_blocks.read_claude_sessions(log_directory, marker.id),
        antigravity_conversation_ids=work_blocks.read_antigravity_conversations(log_directory, marker.id),
    )
    listed[marker.id] = ListedWorkBlock(
        marker.id, state, running_record, last_heartbeat_at=marker.last_heartbeat_at, deadline=marker.deadline
    )


def read_notes(record_repo: Path, warnings: list[Failure]) -> list[KeptNote]:
    """Every note in the record repo, journal entries and interventions included; a warning for each unreadable one."""
    kept_notes = []
    for folder_name in records.NOTE_FOLDERS:
        for note_file in sorted((record_repo / folder_name).glob("*.md")):
            # A file not named by a record id, such as a README, is not a note.
            if not records.RECORD_ID_PATTERN.fullmatch(note_file.stem):
                continue
            try:
                note = records.parse_note(note_file.read_text(encoding="utf-8")).record
            except (OSError, UnicodeDecodeError):
                note = None
            if note is None:
                warnings.append(record_unreadable_failure(note_file))
            else:
                kept_notes.append(KeptNote(note, note_file))
    return kept_notes


def read_mistakes(record_repo: Path, warnings: list[Failure]) -> list[KeptMistake]:
    """Every marked mistake in the record repo, read as `goodall mistake list` reads them; unreadable ones warn."""
    kept_mistakes = []
    for mistake_file in sorted((record_repo / records.MISTAKES_FOLDER).glob("*.md")):
        if not records.RECORD_ID_PATTERN.fullmatch(mistake_file.stem):
            continue
        read = read_mistake_file(record_repo, mistake_file.stem)
        if isinstance(read, Failure):
            warnings.append(read)
        else:
            kept_mistakes.append(KeptMistake(read, mistake_file))
    return kept_mistakes


def find_agent_sessions(
    log_directory: Path, listed: list[ListedWorkBlock], now: datetime, warnings: list[Failure]
) -> None:
    """Find, for each work block, the copied agent sessions of every app family that belong to it.

    By the rule `goodall delete` uses: a copied agent session belongs to a
    work block when its record names it, or when one of its records carries
    a time inside the work block (ADR 0019). A work block still running is
    looked at up to now, or, when overdue, up to its last heartbeat.
    """
    problems: list[str] = []
    for app_family in agent_session_copies.APP_FAMILIES:
        copied = app_family.find_copied_agent_sessions(log_directory)
        problems.extend(copied.problems)
        for work_block in listed:
            work_block.agent_sessions[app_family.name] = sessions_of(
                app_family, copied.agent_sessions, work_block, now, problems
            )
    if problems:
        warnings.append(copies_unreadable_failure(problems))


def sessions_of(
    app_family: AppFamily,
    copied: list[AgentSession],
    work_block: ListedWorkBlock,
    now: datetime,
    problems: list[str],
) -> list[AgentSession]:
    """The copied agent sessions of one app family that belong to one work block; none for a deleted one."""
    record = work_block.record
    if record is None:
        return []
    ended_at = record.ended_at
    if ended_at is None and work_block.state == OVERDUE:
        ended_at = work_block.last_heartbeat_at
    if ended_at is None and work_block.state == PAST_TIME_LIMIT:
        ended_at = work_block.deadline
    if ended_at is None:
        ended_at = now
    named = ids_named_in_record(app_family, record)
    belonging = []
    for agent_session in copied:
        if agent_session.id in named:
            belonging.append(agent_session)
            continue
        try:
            if app_family.has_record_inside(agent_session, record.started_at, ended_at):
                belonging.append(agent_session)
        except OSError as error:
            problems.append(f"{app_family.name} agent session {agent_session.id}: {describe_error(error)}.")
    return belonging


def count_telemetry(log_directory: Path, work_block_id: str, warnings: list[Failure]) -> TelemetryCounts:
    """Count a work block's telemetry lines and receipts, and check they agree (goodall.capture.telemetry_receipts).

    check_receipts reads each file it names whatever it is, so each is
    looked at first: a symbolic link could lead out of the log directory,
    and a named pipe would never finish reading. When any is not a plain
    file inside the log directory, nothing is counted and a warning says
    why, and `goodall logs <id>` lists that file as unreadable.
    """
    telemetry_directory = telemetry_capture.TelemetryFiles(log_directory, work_block_id).telemetry_directory
    try:
        directory_status = os.stat(telemetry_directory, follow_symlinks=False)
    except FileNotFoundError:
        return TelemetryCounts()
    except OSError as error:
        warnings.append(telemetry_unreadable_failure(telemetry_directory, describe_error(error)))
        return TelemetryCounts()
    if not stat.S_ISDIR(directory_status.st_mode) or not is_inside(telemetry_directory, log_directory):
        warnings.append(
            telemetry_unreadable_failure(telemetry_directory, "it is not a folder inside the log directory")
        )
        return TelemetryCounts()
    receipt_log_present = False
    for file_name in [*telemetry_receipts.TELEMETRY_FILE_NAMES, telemetry_receipts.RECEIPT_FILE_NAME]:
        try:
            file_status = os.stat(telemetry_directory / file_name, follow_symlinks=False)
        except FileNotFoundError:
            continue
        except OSError as error:
            warnings.append(telemetry_unreadable_failure(telemetry_directory, describe_error(error)))
            return TelemetryCounts()
        if not stat.S_ISREG(file_status.st_mode):
            warnings.append(telemetry_unreadable_failure(telemetry_directory, f"{file_name} is not a plain file"))
            return TelemetryCounts()
        if file_name == telemetry_receipts.RECEIPT_FILE_NAME:
            receipt_log_present = True
    try:
        check = telemetry_receipts.check_receipts(telemetry_directory)
    except OSError as error:
        warnings.append(telemetry_unreadable_failure(telemetry_directory, describe_error(error)))
        return TelemetryCounts()
    receipts_agree = None
    # Telemetry an OpenTelemetry Collector wrote has no receipt log, so nothing to agree with.
    if receipt_log_present:
        receipts_agree = not check.problems()
    return TelemetryCounts(check.line_count, check.receipt_count, receipts_agree)


def is_inside(path: Path, folder: Path) -> bool:
    """True when `path`, with every symbolic link followed, is inside `folder`, with every link followed too."""
    try:
        return Path(os.path.realpath(path)).is_relative_to(Path(os.path.realpath(folder)))
    except (OSError, ValueError):
        return False


# ---------------------------------------------------------------------------
# One work block's raw record files


def raw_files_of(log_directory: Path, work_block: ListedWorkBlock, warnings: list[Failure]) -> list[RawFile]:
    """Every raw record file of one work block in the log directory: its agent session copies, then its telemetry."""
    raw_files = []
    problems = []
    for app_family in agent_session_copies.APP_FAMILIES:
        for agent_session in work_block.agent_sessions.get(app_family.name, []):
            try:
                places = app_family.copied_places(log_directory, agent_session.id)
            except OSError as error:
                problems.append(
                    f"The copies of {app_family.name} agent session {agent_session.id}: {describe_error(error)}."
                )
                continue
            for place in places:
                for path in files_at(place):
                    raw_files.append(inspect_raw_file(path, AGENT_SESSION_COPY))
    if work_block.state != DELETED:
        telemetry_directory = telemetry_capture.TelemetryFiles(log_directory, work_block.id).telemetry_directory
        for path in files_at(telemetry_directory):
            raw_files.append(inspect_raw_file(path, TELEMETRY))
    unreadable_count = 0
    for raw_file in raw_files:
        if raw_file.state == UNREADABLE:
            unreadable_count += 1
    if unreadable_count:
        problems.append(f"{unreadable_count} of its raw record files could not be read; they are marked unreadable.")
    if problems:
        warnings.append(copies_unreadable_failure(problems))
    return raw_files


def files_at(place: Path) -> list[Path]:
    """`place` itself when it is not a folder, or every file under it at any depth, in name order; none if missing.

    Symbolic links are listed, never followed, so a link cannot lead the
    count outside the log directory. A folder that cannot be listed is
    itself listed, so it shows as unreadable rather than as nothing.
    """
    try:
        place_status = os.stat(place, follow_symlinks=False)
    except OSError:
        return []
    if not stat.S_ISDIR(place_status.st_mode):
        return [place]
    found = []
    # os.walk skips a folder it cannot list unless asked; each one is recorded as a path to warn about.
    for folder, _, file_names in os.walk(place, onerror=lambda error: found.append(Path(str(error.filename)))):
        for file_name in file_names:
            found.append(Path(folder) / file_name)
    return sorted(found)


def inspect_raw_file(path: Path, kind: str) -> RawFile:
    """Read one raw record file through, counting its lines and checking it parses; nothing of it is kept."""
    try:
        # O_NOFOLLOW refuses a symbolic link; O_NONBLOCK keeps a named pipe from waiting.
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return RawFile(path, kind, None, UNREADABLE)
    line_count = 0
    parses = True
    try:
        with os.fdopen(descriptor, "rb") as opened_file:
            # A named pipe or a device is not a record, and reading one could wait for ever or never end.
            if not stat.S_ISREG(os.fstat(opened_file.fileno()).st_mode):
                return RawFile(path, kind, None, UNREADABLE)
            if path.suffix == ".json":
                content = opened_file.read()
                line_count = count_lines(content)
                parses = is_json(content)
            else:
                for line in opened_file:
                    line_count += 1
                    if path.suffix == ".jsonl" and line.strip() and not is_json(line):
                        parses = False
    except OSError:
        return RawFile(path, kind, None, UNREADABLE)
    if not parses:
        return RawFile(path, kind, line_count, UNPARSEABLE)
    return RawFile(path, kind, line_count, READABLE)


def count_lines(content: bytes) -> int:
    """How many lines `content` holds, the last one counted even without a line break."""
    line_count = content.count(b"\n")
    if content and not content.endswith(b"\n"):
        line_count += 1
    return line_count


def is_json(content: bytes) -> bool:
    """True when `content` is one JSON value. A value nested too deep for Python to read counts as not JSON."""
    try:
        json.loads(content)
    except (ValueError, RecursionError):
        return False
    return True


# ---------------------------------------------------------------------------
# --raw: one file, byte for byte


def print_raw(terminal: Terminal, typed_path: str) -> int:
    """Print the one file `typed_path` names inside the log directory, byte for byte, and return the exit code.

    `typed_path` is relative to the log directory, as `goodall logs <id>`
    lists paths, or a full path. It is never repeated back.
    """
    eval_reading = find_eval_to_read()
    if isinstance(eval_reading, list):
        terminal.show_failures(eval_reading)
        return exit_codes.ERROR
    if not eval_reading.log_directory_readable:
        terminal.show_failures(eval_reading.warnings)
        return exit_codes.ERROR
    log_directory = eval_reading.log_directory
    try:
        real_log_directory = Path(os.path.realpath(log_directory))
        candidate = Path(typed_path)
        if not candidate.is_absolute():
            candidate = log_directory / candidate
        # Resolves `..` and every symbolic link, so where it really leads is what is checked.
        real_path = Path(os.path.realpath(candidate))
    except (OSError, ValueError):
        terminal.show_failures([raw_not_a_file_failure()])
        return exit_codes.USAGE_ERROR
    if not real_path.is_relative_to(real_log_directory):
        terminal.show_failures([raw_outside_failure(log_directory)])
        return exit_codes.USAGE_ERROR
    try:
        path_status = os.stat(real_path, follow_symlinks=False)
    except OSError as error:
        if names_no_file(error):
            terminal.show_failures([raw_not_a_file_failure()])
            return exit_codes.USAGE_ERROR
        terminal.show_failures([raw_unreadable_failure(describe_error(error))])
        return exit_codes.ERROR
    if not stat.S_ISREG(path_status.st_mode):
        terminal.show_failures([raw_not_a_file_failure()])
        return exit_codes.USAGE_ERROR
    try:
        descriptor = os.open(real_path, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError as error:
        terminal.show_failures([raw_unreadable_failure(describe_error(error))])
        return exit_codes.ERROR
    with os.fdopen(descriptor, "rb") as opened_file:
        while True:
            try:
                chunk = opened_file.read(RAW_CHUNK_BYTES)
            except OSError as error:
                terminal.show_failures([raw_unreadable_failure(describe_error(error))])
                return exit_codes.ERROR
            if not chunk:
                break
            try:
                terminal.write_bytes(chunk)
            except BrokenPipeError:
                # The reader stopped reading (`goodall logs --raw FILE | head`): it has what it wanted,
                # so goodall stops quietly. Nothing was wrong with the file.
                terminal.discard_closed_output()
                return exit_codes.SUCCESS
    return exit_codes.SUCCESS


def names_no_file(error: OSError) -> bool:
    """True when looking at a path failed because the path names no file, not because a file could not be read.

    Nothing there, a part of the path that is a file and not a folder, and
    a name too long for the disk all mean the path names no file.
    """
    return error.errno in (errno.ENOENT, errno.ENOTDIR, errno.ENAMETOOLONG)


# ---------------------------------------------------------------------------
# Showing it as text


def show_list(terminal: Terminal, eval_to_read: EvalToRead, listed: list[ListedWorkBlock]) -> None:
    """Show the eval, then each work block as a short block of facts, newest first."""
    terminal.show_facts(eval_facts(eval_to_read))
    if not listed:
        terminal.show_paragraph("No work block has been recorded in this eval yet. To start one, run goodall start.")
        return
    unsettled = 0
    for work_block in listed:
        terminal.show_facts(work_block_facts(work_block))
        if work_block.state in (OVERDUE, PAST_TIME_LIMIT, WAITING):
            unsettled += 1
    terminal.show_paragraph(
        "To see one work block's raw records, with their paths and line counts, run goodall logs and its id."
    )
    if unsettled:
        terminal.show_paragraph(
            "goodall logs changes nothing, so a work block nobody stopped stays overdue here, and a record waiting "
            "in the log directory stays waiting. Run goodall status to close the one and record the other."
        )


def show_detail(
    terminal: Terminal, eval_to_read: EvalToRead, work_block: ListedWorkBlock, raw_files: list[RawFile]
) -> None:
    """Show one work block: its facts, its fixes, notes and mistakes, and its raw record files with line counts."""
    terminal.show_facts(eval_facts(eval_to_read) + work_block_facts(work_block) + record_facts(work_block))
    record_repo = eval_to_read.record_repo
    log_directory = eval_to_read.log_directory

    terminal.show_paragraph("Work block fixes:")
    fix_rows = []
    for fix in work_block.fixes:
        fix_rows.append([fix.id, describe_moment(fix.written_at), fix.workstream or "-"])
    show_rows_or_none(terminal, ["Fix", "Written", "Workstream"], fix_rows)

    terminal.show_paragraph("Notes:")
    note_rows = []
    for kept_note in work_block.notes:
        note_rows.append([describe_moment(kept_note.note.occurred_at), relative_path_text(kept_note.path, record_repo)])
    show_rows_or_none(terminal, ["About", "File in the record repo"], note_rows)

    terminal.show_paragraph("Mistakes:")
    mistake_rows = []
    for kept_mistake in work_block.mistakes:
        mistake_rows.append(
            [
                describe_moment(kept_mistake.mistake.marked_at),
                kept_mistake.mistake.impact,
                relative_path_text(kept_mistake.path, record_repo),
            ]
        )
    show_rows_or_none(terminal, ["Marked", "Impact", "File in the record repo"], mistake_rows)

    terminal.show_paragraph("Raw records in the log directory, with line counts (their contents are not shown):")
    raw_rows = []
    for raw_file in raw_files:
        raw_rows.append(
            [describe_line_count(raw_file), raw_file.state, relative_path_text(raw_file.path, log_directory)]
        )
    show_rows_or_none(terminal, ["Lines", "State", "Path"], raw_rows)
    if raw_files:
        first_path = relative_path_text(raw_files[0].path, log_directory)
        terminal.show_paragraph("To print one of them byte for byte, run goodall logs --raw with its path, such as:")
        terminal.show_commands((f"goodall logs --raw {shlex.quote(first_path)}",), label_word="Run")


def show_rows_or_none(terminal: Terminal, column_names: list[str], rows: list[list[str]]) -> None:
    """Show rows under their column names, or the word none when there are no rows."""
    if rows:
        terminal.show_rows(column_names, rows)
    else:
        terminal.show_paragraph("none")


def eval_facts(eval_to_read: EvalToRead) -> list[tuple[str, str]]:
    """The eval's name and its two folders, as facts."""
    return [
        ("Eval", eval_to_read.eval_for_this_account.eval_config.name),
        ("Record repo", str(eval_to_read.record_repo)),
        ("Log directory", str(eval_to_read.log_directory)),
    ]


def work_block_facts(work_block: ListedWorkBlock) -> list[tuple[str, str]]:
    """One work block's facts as the list shows them: who, what for, when, and how much was recorded."""
    facts = [("Work block", work_block.id), ("State", describe_state(work_block))]
    record = work_block.record
    if record is not None:
        facts.append(("Contributor", record.contributor_id))
        facts.append(("Workstream", describe_workstream(record, work_block.workstream)))
        facts.append(("Started", describe_moment(record.started_at)))
        facts.append(("Ended", describe_end(record, work_block.last_heartbeat_at)))
        facts.append(("Agent sessions", describe_agent_sessions(work_block)))
        facts.append(("Telemetry", describe_telemetry(work_block.telemetry)))
    facts.append(("Notes", str(len(work_block.notes))))
    facts.append(("Mistakes", str(len(work_block.mistakes))))
    return facts


def record_facts(work_block: ListedWorkBlock) -> list[tuple[str, str]]:
    """What else one work block's record says, for `goodall logs <id>`."""
    record = work_block.record
    if record is None:
        return [("Record", str(work_block.record_path))]
    record_place = "its marker in the log directory, while it runs"
    if work_block.record_path is not None:
        record_place = str(work_block.record_path)
    machine = record.machine
    machine_parts = [machine.hostname]
    if machine.macos_version is not None:
        machine_parts.append(f"macOS {machine.macos_version}")
    machine_parts.append(f"goodall {machine.goodall_version}")
    if machine.claude_code_version is not None:
        machine_parts.append(f"Claude Code {machine.claude_code_version}")
    return [
        ("Record", record_place),
        ("Account mode", record.account_mode or "not recorded"),
        ("Continues", record.continues_work_block_id or "none"),
        ("Telemetry state", record.telemetry or "not recorded"),
        ("Machine", ", ".join(machine_parts)),
    ]


def describe_state(work_block: ListedWorkBlock) -> str:
    """What state a work block is in, for a person."""
    if work_block.deleted is not None:
        return f"deleted {describe_moment(work_block.deleted.deleted_at)}, with goodall delete"
    if work_block.state == ACTIVE:
        return "active: recording now"
    if work_block.state == OVERDUE:
        return "overdue: nobody stopped it, and goodall status will close it at its last heartbeat"
    if work_block.state == PAST_TIME_LIMIT:
        return "past its time limit: goodall status will end it at its deadline"
    if work_block.state == WAITING:
        return "waiting: ended, and its record is still in the log directory, for goodall status to record"
    return "ended"


def describe_workstream(record: records.WorkBlockRecord, effective_workstream: str | None) -> str:
    """The workstream a work block counts towards, and the one recorded when a fix changed it.

    `effective_workstream` is None only when goodall worked none out, which
    read_work_blocks never leaves for a work block with a record; it is
    said so rather than hidden behind the recorded one.
    """
    if effective_workstream is None:
        return f"{record.workstream} (as recorded; goodall did not work out whether a fix changed it)"
    if effective_workstream != record.workstream:
        return f"{effective_workstream} (fixed; recorded as {record.workstream})"
    return effective_workstream


def describe_end(record: records.WorkBlockRecord, last_heartbeat_at: datetime | None) -> str:
    """When a work block ended, and how when it was not a clean stop; or that it has not ended."""
    if record.ended_at is None:
        if last_heartbeat_at is None:
            return "not yet"
        return f"not yet; last heartbeat {describe_moment(last_heartbeat_at)}"
    ended = describe_moment(record.ended_at)
    if record.end_state == "inferred":
        return f"{ended}, inferred: nobody stopped it, so goodall closed it at its last heartbeat"
    if record.end_state == "abnormal":
        return f"{ended}, abnormal: goodall could not read its marker"
    if record.end_state == records.TIMED_OUT_END_STATE and record.time_limit_minutes is not None:
        time_limit = describe_duration(timedelta(minutes=record.time_limit_minutes))
        return f"{ended}, timed out: goodall stopped it at its time limit of {time_limit}"
    return ended


def describe_agent_sessions(work_block: ListedWorkBlock) -> str:
    """How many copied agent sessions of each app family a work block has, such as `Claude 2`, or none."""
    parts = []
    for app_family in agent_session_copies.APP_FAMILIES:
        count = len(work_block.agent_sessions.get(app_family.name, []))
        if count:
            parts.append(f"{app_family.name} {count}")
    if not parts:
        return "none copied"
    return ", ".join(parts)


def describe_telemetry(telemetry: TelemetryCounts) -> str:
    """A work block's telemetry lines, and whether its receipt log agrees with them."""
    if telemetry.line_count == 0 and telemetry.receipt_count == 0:
        return "none"
    lines = f"{telemetry.line_count} lines"
    if telemetry.line_count == 1:
        lines = "1 line"
    if telemetry.receipts_agree is None:
        return f"{lines}, no receipt log"
    if telemetry.receipts_agree:
        return f"{lines}, receipts agree"
    return f"{lines}, receipts disagree: some lines or receipts are missing or different"


def describe_line_count(raw_file: RawFile) -> str:
    """A raw record file's line count, or a dash when it could not be read."""
    if raw_file.line_count is None:
        return "-"
    return str(raw_file.line_count)


def relative_path_text(path: Path, folder: Path) -> str:
    """`path` relative to `folder` when it is inside it, as a person copies it; otherwise in full."""
    if path.is_relative_to(folder):
        return str(path.relative_to(folder))
    return str(path)


# ---------------------------------------------------------------------------
# Showing it as JSON


def list_document(
    eval_to_read: EvalToRead | None, listed: list[ListedWorkBlock], warnings: list[Failure], failures: list[Failure]
) -> dict[str, object]:
    """The `goodall logs --json` document. Its keys never change; `eval` and the folders are null on failure."""
    work_block_documents = []
    for work_block in listed:
        work_block_documents.append(work_block_document(work_block))
    document = eval_document(eval_to_read)
    document["work_blocks"] = work_block_documents
    document["warnings"] = failures_as_json(warnings)
    document["failures"] = failures_as_json(failures)
    return document


def detail_document(
    eval_to_read: EvalToRead | None,
    work_block: ListedWorkBlock | None,
    raw_files: list[RawFile],
    warnings: list[Failure],
    failures: list[Failure],
) -> dict[str, object]:
    """The `goodall logs <id> --json` document. Its keys never change; `work_block` is null on failure."""
    work_block_entry = None
    fix_documents = []
    note_documents = []
    mistake_documents = []
    raw_documents = []
    if work_block is not None and eval_to_read is not None:
        record_repo = eval_to_read.record_repo
        work_block_entry = work_block_document(work_block)
        work_block_entry.update(record_document(work_block, eval_to_read))
        for fix in work_block.fixes:
            fix_documents.append(
                {
                    "id": fix.id,
                    "written_at": work_blocks.format_timestamp(fix.written_at),
                    "workstream": fix.workstream,
                    "path": str(records.relative_path_for(fix)),
                }
            )
        for kept_note in work_block.notes:
            note_documents.append(
                {
                    "id": kept_note.note.id,
                    "occurred_at": work_blocks.format_timestamp(kept_note.note.occurred_at),
                    "written_at": work_blocks.format_timestamp(kept_note.note.written_at),
                    "path": relative_path_text(kept_note.path, record_repo),
                }
            )
        for kept_mistake in work_block.mistakes:
            mistake = kept_mistake.mistake
            mistake_documents.append(
                {
                    "id": mistake.id,
                    "marked_at": work_blocks.format_timestamp(mistake.marked_at),
                    "impact": mistake.impact,
                    "made_by": mistake.made_by,
                    "caught": mistake.caught,
                    "path": relative_path_text(kept_mistake.path, record_repo),
                }
            )
    log_directory = None
    if eval_to_read is not None:
        log_directory = eval_to_read.log_directory
    for raw_file in raw_files:
        path_text = str(raw_file.path)
        if log_directory is not None:
            path_text = relative_path_text(raw_file.path, log_directory)
        raw_documents.append(
            {"path": path_text, "kind": raw_file.kind, "line_count": raw_file.line_count, "state": raw_file.state}
        )
    document = eval_document(eval_to_read)
    document["work_block"] = work_block_entry
    document["work_block_fixes"] = fix_documents
    document["notes"] = note_documents
    document["mistakes"] = mistake_documents
    document["raw_records"] = raw_documents
    document["warnings"] = failures_as_json(warnings)
    document["failures"] = failures_as_json(failures)
    return document


def eval_document(eval_to_read: EvalToRead | None) -> dict[str, object]:
    """The eval's name and folders for --json, each null when goodall could not find the eval."""
    if eval_to_read is None:
        return {"eval": None, "record_repo": None, "log_directory": None}
    return {
        "eval": {"name": eval_to_read.eval_for_this_account.eval_config.name},
        "record_repo": str(eval_to_read.record_repo),
        "log_directory": str(eval_to_read.log_directory),
    }


def work_block_document(work_block: ListedWorkBlock) -> dict[str, object]:
    """One work block in --json, with the same keys whatever its state; times are UTC, as in records."""
    agent_session_counts = {}
    for app_family in agent_session_copies.APP_FAMILIES:
        agent_session_counts[app_family.name.lower()] = len(work_block.agent_sessions.get(app_family.name, []))
    contributor_id = None
    recorded_workstream = None
    started_at = None
    ended_at = None
    end_state = None
    if work_block.record is not None:
        contributor_id = work_block.record.contributor_id
        recorded_workstream = work_block.record.workstream
        started_at = work_blocks.format_timestamp(work_block.record.started_at)
        if work_block.record.ended_at is not None:
            ended_at = work_blocks.format_timestamp(work_block.record.ended_at)
        end_state = work_block.record.end_state
    deleted_at = None
    if work_block.deleted is not None:
        contributor_id = work_block.deleted.contributor_id
        deleted_at = work_blocks.format_timestamp(work_block.deleted.deleted_at)
    last_heartbeat_at = None
    if work_block.last_heartbeat_at is not None:
        last_heartbeat_at = work_blocks.format_timestamp(work_block.last_heartbeat_at)
    return {
        "id": work_block.id,
        "state": work_block.state,
        "contributor_id": contributor_id,
        "workstream": work_block.workstream,
        "recorded_workstream": recorded_workstream,
        "started_at": started_at,
        "ended_at": ended_at,
        "end_state": end_state,
        "last_heartbeat_at": last_heartbeat_at,
        "deleted_at": deleted_at,
        "agent_session_copies": agent_session_counts,
        "telemetry": dataclasses.asdict(work_block.telemetry),
        "note_count": len(work_block.notes),
        "mistake_count": len(work_block.mistakes),
    }


def record_document(work_block: ListedWorkBlock, eval_to_read: EvalToRead) -> dict[str, object]:
    """What else one work block's record says, added to its entry in `goodall logs <id> --json`.

    `record_path` is relative to the folder `record_kept_in` names
    (`record_repo`, or `log_directory` for a record still waiting), so the
    document names no account's folders; both are null for a work block
    still running, whose record is its marker.
    """
    record_path = None
    record_kept_in = None
    if work_block.record_path is not None:
        record_kept_in = "record_repo"
        folder = eval_to_read.record_repo
        if work_block.record_path.is_relative_to(eval_to_read.log_directory):
            record_kept_in = "log_directory"
            folder = eval_to_read.log_directory
        record_path = relative_path_text(work_block.record_path, folder)
    record = work_block.record
    if record is None:
        return {
            "record_path": record_path,
            "record_kept_in": record_kept_in,
            "account_mode": None,
            "continues_work_block_id": None,
            "telemetry_state": None,
            "claude_session_ids": [],
            "antigravity_conversation_ids": [],
            "machine": None,
        }
    return {
        "record_path": record_path,
        "record_kept_in": record_kept_in,
        "account_mode": record.account_mode,
        "continues_work_block_id": record.continues_work_block_id,
        "telemetry_state": record.telemetry,
        "claude_session_ids": list(record.claude_session_ids),
        "antigravity_conversation_ids": list(record.antigravity_conversation_ids),
        "machine": dataclasses.asdict(record.machine),
    }


def report_failures(
    terminal: Terminal,
    request: LogsRequest,
    failures: list[Failure],
    exit_code: int,
    warnings: list[Failure] | None = None,
) -> int:
    """Show failures as text, or as the document of the form asked for, and return `exit_code`."""
    if warnings is None:
        warnings = []
    if not request.as_json:
        terminal.show_failures(failures)
        terminal.show_warnings(warnings)
        return exit_code
    if request.work_block_id is None:
        terminal.write_json(list_document(None, [], warnings, failures))
    else:
        terminal.write_json(detail_document(None, None, [], warnings, failures))
    return exit_code


# ---------------------------------------------------------------------------
# Failures and warnings, each with a next step


def work_block_id_invalid_failure() -> Failure:
    """The usage failure for an id that is not shaped like a work block id. It never repeats what was typed."""
    return Failure(
        kind="logs_work_block_id_invalid",
        what_happened="The id given is not a work block id. Nothing was shown.",
        why=(
            f"A work block id looks like {records.EXAMPLE_RECORD_ID}: the UTC time it started, the contributor id "
            "and eight random characters."
        ),
        what_to_do_next="List the work blocks, copy one id, and run goodall logs with it.",
        commands_to_try=("goodall logs",),
    )


def work_block_not_found_failure(work_block_id: str) -> Failure:
    """The failure for a well-formed id that names no work block in this eval."""
    return Failure(
        kind="logs_work_block_not_found",
        what_happened=f"No work block in this eval has the id {work_block_id}.",
        why=(
            "goodall logs looks in the record repo's work-blocks folder, and in the log directory for a work block "
            "still running or a record still waiting."
        ),
        what_to_do_next="List the work blocks, copy the id of the one you mean, and run goodall logs with it.",
        commands_to_try=("goodall logs",),
    )


def log_directory_unreadable_failure(settings: LocalSettings, problem: str) -> Failure:
    """The warning for a log directory goodall cannot reach: the record repo is listed without raw records."""
    return Failure(
        kind="logs_log_directory_unreadable",
        what_happened=(
            f"The log directory {settings.log_directory.as_written} {problem}, so only what the record repo holds "
            "is shown, with no raw records and no work block still running."
            + where_goodall_looked(settings.log_directory)
        ),
        why="Raw records, and the state of a running work block, are kept in the log directory.",
        what_to_do_next=(
            "If the log directory is on an external drive, connect it. Otherwise correct log_directory in "
            f"{settings.settings_file}. Then run goodall logs again."
        ),
    )


def record_unreadable_failure(record_file: Path) -> Failure:
    """The warning for a record file goodall cannot read as the record it should be."""
    return Failure(
        kind="logs_record_unreadable",
        what_happened=f"The file {record_file} cannot be read as a goodall record, so it is left out.",
        why="Goodall reads each record in the shape it wrote it; a file edited by hand, or cut short, may not be.",
        what_to_do_next=(
            "Look at the file. If it is in the record repo, git log -p shows how it changed, and git restore can "
            "put back the last committed version. If it cannot be mended, tell the researcher who runs the eval."
        ),
    )


def marker_damaged_failure() -> Failure:
    """The warning for a marker goodall cannot read; goodall logs leaves it, as it leaves everything."""
    return Failure(
        kind="logs_marker_damaged",
        what_happened="The marker of a running work block cannot be read, so that work block is not listed.",
        why="goodall logs changes nothing, so it leaves the marker as it is.",
        what_to_do_next=(
            "Run goodall status, which keeps the marker aside and records the work block with the end state abnormal."
        ),
        commands_to_try=("goodall status",),
    )


def folder_unreadable_failure(folder: Path, problem: str) -> Failure:
    """The warning for a folder goodall reads that it cannot list: what is in it is left out."""
    return Failure(
        kind="logs_folder_unreadable",
        what_happened=f"The folder {folder} cannot be read ({problem}), so what is in it is left out.",
        why="goodall logs shows only what it can read, and an unreadable folder would otherwise look empty.",
        what_to_do_next=(
            "Make sure this macOS user account can read the folder, for example with chmod u+rx on it, "
            "then run goodall logs again."
        ),
    )


def marker_unreadable_failure(folder: Path, problem: str) -> Failure:
    """The warning for a running work block goodall could not look for, because a folder could not be read."""
    return Failure(
        kind="logs_marker_unreadable",
        what_happened=(
            f"Goodall could not look for a running work block in {folder}: {problem}. "
            "A work block still running, if there is one, is not listed."
        ),
        why="The running work block's marker, and the records waiting beside it, are kept in that folder.",
        what_to_do_next=(
            "Make sure this macOS user account can read the folder and the folders in it, for example with "
            "chmod -R u+rX on it, then run goodall logs again."
        ),
    )


def copies_unreadable_failure(problems: list[str]) -> Failure:
    """The warning for agent session copies or raw record files goodall could not read; their counts may be short."""
    return Failure(
        kind="logs_raw_records_unreadable",
        what_happened="Goodall could not read all of the raw records: " + " ".join(problems),
        why="A count or a state can only come from a file goodall can read, so some shown here may be short.",
        what_to_do_next=(
            "Make sure this macOS user account can read everything in the log directory, then run goodall logs again."
        ),
    )


def telemetry_unreadable_failure(telemetry_directory: Path, problem: str) -> Failure:
    """The warning for a work block's telemetry goodall could not read."""
    return Failure(
        kind="logs_telemetry_unreadable",
        what_happened=f"The telemetry in {telemetry_directory} could not be read: {problem}.",
        why="Its lines and receipts are counted, and checked against each other, by reading them.",
        what_to_do_next=(
            "Make sure this macOS user account can read the folder and its files, then run goodall logs again."
        ),
    )


def raw_combined_failure() -> Failure:
    """The usage failure for --raw given with a work block id or --json."""
    return Failure(
        kind="logs_raw_combined",
        what_happened="--raw prints one file, so it takes no work block id and no --json. Nothing was printed.",
        why="It prints the file exactly as it is, and nothing else, so its output is the file.",
        what_to_do_next="Run goodall logs --raw with only the file's path, as goodall logs lists it for a work block.",
    )


def raw_outside_failure(log_directory: Path) -> Failure:
    """The usage failure for a --raw path that leads outside the log directory. It never repeats the path."""
    return Failure(
        kind="logs_raw_outside_log_directory",
        what_happened="The path given leads outside the log directory, so nothing was printed.",
        why=(
            f"goodall logs --raw prints raw records, which are all in the log directory, {log_directory}, and "
            "follows .. and symbolic links to where they really lead before it checks."
        ),
        what_to_do_next=(
            "Copy a path from the raw records goodall logs lists for a work block, relative to the log directory, "
            "and run goodall logs --raw with it."
        ),
        commands_to_try=("goodall logs",),
    )


def raw_not_a_file_failure() -> Failure:
    """The usage failure for a --raw path that names no file. It never repeats the path."""
    return Failure(
        kind="logs_raw_not_a_file",
        what_happened="The path given names no file in the log directory, so nothing was printed.",
        why="goodall logs --raw prints one file; a folder, or a path with nothing there, cannot be printed.",
        what_to_do_next=(
            "Copy a path from the raw records goodall logs lists for a work block, relative to the log directory, "
            "and run goodall logs --raw with it."
        ),
        commands_to_try=("goodall logs",),
    )


def raw_unreadable_failure(problem: str) -> Failure:
    """The failure for a file in the log directory that goodall could not read through."""
    return Failure(
        kind="logs_raw_unreadable",
        what_happened=f"The file could not be read: {problem}. What was printed, if anything, is not the whole file.",
        why="goodall logs --raw prints a file by reading it, and this macOS user account could not.",
        what_to_do_next=(
            "Make sure this macOS user account can read the file, then run the same goodall logs --raw command again."
        ),
    )

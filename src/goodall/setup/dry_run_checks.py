"""The checks of `goodall dry-run`: did the last finished work block record everything it should have?

`goodall dry-run` (goodall.setup.dry_run) runs `dry_run_checks()` after the
three settings checks it depends on. Each check confirms one piece of what a
real work block leaves behind, so that breaking one piece fails exactly one
line (goodall-ayy.3):

1. a finished work block is on record (the group "Last work block");
2. its record is committed in the record repo at `work-blocks/<id>.json`;
3. no copy of agent sessions is still waiting under
   `transcript-sync/work-blocks-to-copy/`;
4. one line per app family: the agent sessions that had a record inside the
   work block have a copy in the log directory ("Agent sessions");
5. when telemetry arrived, its receipt log agrees with it ("Telemetry").

Decisions a reader would otherwise reverse-engineer:

- A check looks at the last finished work block, never at a running one and
  never at a rehearsal: goodall does not start work blocks or models for a
  diagnostic (AGENTS.md invariants 5 and 9). The person records a short real
  work block first, then runs this.
- A note is not required. Notes are optional and written by the person
  (ADR 0029), so a work block with none is fine.
- "The app families the eval includes" is decided by what happened: an eval
  config does not list families, so a family counts for this work block when
  one of its agent sessions in this account had a record inside the work
  block, the rule the copying itself uses (goodall.capture.agent_session_copies).
  A family with none passes, with a note saying nothing was there to copy.
  Agent sessions a person deleted on purpose (`goodall delete`) and sessions
  goodall started itself (kept apart, ADR 0038) are not expected in
  `transcripts/`, so they never fail the line.
- A waiting copy is its own failure, and the copy lines wait for it: while
  the note is there the copy has not been made, and saying so once points at
  the real cause. Everything else is independent, so a broken record does not
  hide a broken copy.
- The record check asks git, through the runner, with `--no-optional-locks`
  so that looking never refreshes the repo's index (invariant 5).
- A telemetry file or receipt log that is not a plain file inside the log
  directory is counted by goodall.capture.logs_command.count_telemetry, which
  refuses to read it; that refusal is a failure here too.
"""

from pathlib import PurePosixPath

from goodall.capture import (
    agent_session_copies,
    goodall_started_sessions,
    records,
    telemetry_capture,
    telemetry_receipts,
)
from goodall.capture.logs_command import count_telemetry
from goodall.capture.record_repo import file_versions, run_git
from goodall.capture.source_applications import AppFamily
from goodall.capture.work_block_records import Missing, Recorded, work_block_state
from goodall.core.folders import describe_folder_problem, log_directory_unreachable_failure
from goodall.core.terminal import Failure
from goodall.setup.checks import (
    Check,
    CheckContext,
    CheckOutcome,
    could_not_verify,
    failed,
    passed,
)
from goodall.setup.last_work_block import LastWorkBlock, find_last_work_block
from goodall.setup.settings_checks import RECORD_REPO_FOUND, valid_local_settings

WORK_BLOCK_GROUP = "Last work block"
AGENT_SESSIONS_GROUP = "Agent sessions"
TELEMETRY_GROUP = "Telemetry"

WORK_BLOCK_FOUND = "dry_run.work_block_found"
RECORD_COMMITTED = "dry_run.record_committed"
NOTHING_WAITING_TO_COPY = "dry_run.nothing_waiting_to_copy"
TRANSCRIPTS_COPIED_PREFIX = "dry_run.transcripts_copied."
TELEMETRY_RECEIPTS_SOUND = "dry_run.telemetry_receipts_sound"

# How many missing agent session ids or receipt problems a failure lists, so a long eval's report stays short.
MOST_TO_LIST = 5

NO_TELEMETRY_NOTE = (
    "No telemetry arrived for this work block, so there is no receipt log to check. Telemetry arrives only when "
    "Claude Code's OpenTelemetry endpoint points at goodall's receiver."
)


def last_work_block(context: CheckContext) -> LastWorkBlock:
    """The last finished work block the first check put in the context.

    Trap: it is missing only when a check lists the wrong prerequisites,
    which is a mistake in goodall, so this raises rather than reporting it.
    """
    if context.last_work_block is None:
        raise RuntimeError(f"A check that needs the last work block must list {WORK_BLOCK_FOUND} as a prerequisite.")
    return context.last_work_block


def check_work_block_found(context: CheckContext) -> CheckOutcome:
    """A finished work block is on record, and the log directory it left its copies in can be looked at."""
    local_settings = valid_local_settings(context)
    log_directory_problem = describe_folder_problem(local_settings.log_directory.path, needs_writing=False)
    if log_directory_problem is not None:
        return failed([log_directory_unreachable_failure(local_settings, log_directory_problem)])
    found = find_last_work_block(local_settings.record_repo.path, local_settings.log_directory.path)
    if found is None:
        return failed([no_work_block_failure()])
    context.last_work_block = found
    return passed()


def no_work_block_failure() -> Failure:
    return Failure(
        kind="dry_run_no_finished_work_block",
        what_happened="No finished work block was found, so there is nothing to check.",
        why=(
            "`goodall dry-run` checks what a real work block left behind. It starts nothing and records nothing "
            "itself, so it needs one to have ended."
        ),
        what_to_do_next=(
            "Run goodall start, do a minute of real work with Claude Code, then run goodall stop. After that, run "
            "goodall dry-run again."
        ),
        commands_to_try=("goodall start", "goodall stop", "goodall dry-run"),
    )


def check_record_committed(context: CheckContext) -> CheckOutcome:
    """The work block's record is in the record repo at `work-blocks/<id>.json`, and git has it committed."""
    local_settings = valid_local_settings(context)
    work_block = last_work_block(context)
    record_repo = local_settings.record_repo.path
    log_directory = local_settings.log_directory.path
    relative_path = PurePosixPath(records.WORK_BLOCKS_FOLDER) / f"{work_block.id}.json"
    record_file = record_repo / relative_path

    state = work_block_state(record_repo, log_directory, work_block.id)
    if isinstance(state, Missing):
        return failed([record_missing_failure(work_block.id, relative_path)])
    if state.path != record_file:
        # Only the log directory has a file for it: the record has not reached the record repo yet.
        return failed([record_waiting_failure(work_block.id)])
    if not isinstance(state, Recorded):
        return failed([record_unreadable_failure(work_block.id, relative_path)])

    status = run_git(
        context.runner, record_repo, ["--no-optional-locks", "status", "--porcelain", "--", str(relative_path)]
    )
    if not status.succeeded:
        return failed([record_repo_unreadable_failure(record_repo, status.standard_error.strip())])
    if status.standard_output.strip() != "" or not file_versions(context.runner, record_repo, relative_path):
        return failed([record_not_committed_failure(work_block.id, relative_path)])
    return passed()


def record_waiting_failure(work_block_id: str) -> Failure:
    return Failure(
        kind="dry_run_record_waiting",
        what_happened=(
            f"The record of work block {work_block_id} is still in the log directory, not in the record repo."
        ),
        why=(
            "Goodall keeps an ended work block's record in the log directory until the record repo takes it. "
            "Until then it is not part of the eval's record."
        ),
        what_to_do_next=(
            "Run goodall status: it writes the waiting record to the record repo again, and says what stops it if "
            "something does. Then run goodall dry-run again."
        ),
        commands_to_try=("goodall status",),
    )


def record_missing_failure(work_block_id: str, relative_path: PurePosixPath) -> Failure:
    return Failure(
        kind="dry_run_record_missing",
        what_happened=f"The record of work block {work_block_id} is not in the record repo at {relative_path}.",
        why="Only a record in the record repo is kept as the eval's record of the work block.",
        what_to_do_next=(
            "Run goodall status to see whether goodall can still write it. If it cannot, restore the file from the "
            "record repo's history with git, or run goodall start and goodall stop for a new work block."
        ),
        commands_to_try=("goodall status",),
    )


def record_unreadable_failure(work_block_id: str, relative_path: PurePosixPath) -> Failure:
    return Failure(
        kind="dry_run_record_unreadable",
        what_happened=f"{relative_path} in the record repo is not a readable work block record for {work_block_id}.",
        why="Goodall wrote a record it can read, so the file was changed or damaged afterward.",
        what_to_do_next=(
            "Restore the file from the record repo's history with git (git log -- "
            f"{relative_path} lists its versions), then run goodall dry-run again."
        ),
    )


def record_repo_unreadable_failure(record_repo: object, problem: str) -> Failure:
    return Failure(
        kind="dry_run_record_repo_unreadable",
        what_happened=f"git could not say whether the work block record is committed in {record_repo}: {problem}",
        why="Without git's answer goodall cannot tell a committed record from one that is only a file.",
        what_to_do_next="Run goodall doctor, which checks the record repo, and fix what it names.",
        commands_to_try=("goodall doctor",),
    )


def record_not_committed_failure(work_block_id: str, relative_path: PurePosixPath) -> Failure:
    return Failure(
        kind="dry_run_record_not_committed",
        what_happened=(
            f"The record of work block {work_block_id}, {relative_path}, is in the record repo but is not committed."
        ),
        why="A record that git does not hold has no history, and a change to it would go unnoticed.",
        what_to_do_next=(
            "Run goodall status to see why goodall could not commit it. Commit it yourself only if you know "
            "why: git add and git commit it in the record repo."
        ),
        commands_to_try=("goodall status",),
    )


def check_nothing_waiting_to_copy(context: CheckContext) -> CheckOutcome:
    """No work block still has a note saying its agent sessions are to be copied."""
    local_settings = valid_local_settings(context)
    waiting_ids = agent_session_copies.work_blocks_to_copy(local_settings.log_directory.path)
    if not waiting_ids:
        return passed()
    return failed([copies_waiting_failure(waiting_ids)])


def copies_waiting_failure(waiting_ids: list[str]) -> Failure:
    shown = ", ".join(waiting_ids[:MOST_TO_LIST])
    return Failure(
        kind="dry_run_copies_waiting",
        what_happened=f"The agent sessions of {len(waiting_ids)} work block(s) are still to be copied: {shown}.",
        why=(
            "Goodall leaves a note under transcript-sync/work-blocks-to-copy/ when a work block ends and removes it "
            "once everything was copied. A note that is still there means a copy failed or never ran."
        ),
        what_to_do_next=(
            "Run goodall status: it copies again and says what went wrong, such as a full disk or a file it cannot "
            "read. Then run goodall dry-run again."
        ),
        commands_to_try=("goodall status",),
    )


def make_transcripts_check(app_family: AppFamily) -> Check:
    """The check that one app family's agent sessions in the work block have copies in the log directory."""

    def check_transcripts_copied(context: CheckContext) -> CheckOutcome:
        return check_family_copied(context, app_family)

    return Check(
        id=TRANSCRIPTS_COPIED_PREFIX + app_family.name.lower(),
        group=AGENT_SESSIONS_GROUP,
        summary=f"{app_family.name} agent sessions are copied into the log directory",
        prerequisites=[WORK_BLOCK_FOUND, NOTHING_WAITING_TO_COPY],
        run=check_transcripts_copied,
    )


def check_family_copied(context: CheckContext, app_family: AppFamily) -> CheckOutcome:
    """Every agent session of the family with a record inside the work block has a copy."""
    local_settings = valid_local_settings(context)
    work_block = last_work_block(context)
    log_directory = local_settings.log_directory.path

    deleted = agent_session_copies.read_deleted_agent_sessions(log_directory)
    if deleted is None:
        return could_not_verify(
            [
                Failure(
                    kind="dry_run_deleted_list_unreadable",
                    what_happened=(
                        "The list of agent sessions a person deleted, "
                        f"{agent_session_copies.deleted_file(log_directory)}, cannot be read, so goodall cannot "
                        f"tell which {app_family.name} copies are missing on purpose."
                    ),
                    why="A copy a person deleted with goodall delete is not expected to be there.",
                    what_to_do_next=(
                        "Check that this macOS user account can read that file, then run goodall dry-run again."
                    ),
                )
            ]
        )
    try:
        started_by_goodall = goodall_started_sessions.read_goodall_started_sessions(log_directory)
    except OSError as error:
        return could_not_verify(
            [unreadable_failure(app_family, f"goodall's own sessions could not be listed: {error}")]
        )
    set_apart: set[str] = set()
    for session in started_by_goodall:
        if session.app_family == app_family.name:
            set_apart.add(session.agent_session_id)

    problems: list[str] = []
    expected: set[str] = set()
    found = app_family.find_agent_sessions(log_directory)
    problems.extend(found.problems)
    for agent_session in found.agent_sessions:
        try:
            has_record_inside = app_family.has_record_inside(agent_session, work_block.started_at, work_block.ended_at)
        except OSError as error:
            problems.append(f"{app_family.name} agent session {agent_session.id}: {error.strerror or error}")
            continue
        if (
            has_record_inside
            and (app_family.name, agent_session.id) not in deleted
            and agent_session.id not in set_apart
        ):
            expected.add(agent_session.id)

    if not expected:
        if problems:
            return could_not_verify([unreadable_failure(app_family, "; ".join(problems[:MOST_TO_LIST]))])
        return passed(
            note=(
                f"No {app_family.name} agent session had a record inside this work block, so there was nothing to copy."
            )
        )

    copied = app_family.find_copied_agent_sessions(log_directory)
    problems.extend(copied.problems)
    copied_ids: set[str] = set()
    for agent_session in copied.agent_sessions:
        copied_ids.add(agent_session.id)
    missing = sorted(expected - copied_ids)
    if missing:
        return failed([copies_missing_failure(app_family, missing)])
    if problems:
        return could_not_verify([unreadable_failure(app_family, "; ".join(problems[:MOST_TO_LIST]))])
    return passed()


def copies_missing_failure(app_family: AppFamily, missing: list[str]) -> Failure:
    shown = ", ".join(missing[:MOST_TO_LIST])
    return Failure(
        kind="dry_run_copies_missing",
        what_happened=(
            f"{len(missing)} {app_family.name} agent session(s) had a record inside the last work block but have no "
            f"copy in the log directory: {shown}."
        ),
        why=(
            "Goodall copies an agent session when the work block ends. With no copy, what the session did is not in "
            "the eval's record, and the application may delete its own files."
        ),
        what_to_do_next=(
            "Run goodall status to copy again; it says what stops a copy if something does. If the log directory was "
            "moved or emptied, copies of sessions the application still holds are made only while a work block's "
            "copy note exists, so record a new work block and check again."
        ),
        commands_to_try=("goodall status",),
    )


def unreadable_failure(app_family: AppFamily, problem: str) -> Failure:
    return Failure(
        kind="dry_run_copies_unreadable",
        what_happened=f"Goodall could not finish looking at {app_family.name} agent sessions: {problem}",
        why="Without looking at them goodall cannot tell whether every copy is there.",
        what_to_do_next=(
            "Check that this macOS user account can read the application's folders and the log directory, then run "
            "goodall dry-run again."
        ),
    )


def check_telemetry_receipts_sound(context: CheckContext) -> CheckOutcome:
    """When telemetry arrived for the work block, its receipt log agrees with the lines stored."""
    local_settings = valid_local_settings(context)
    work_block = last_work_block(context)
    log_directory = local_settings.log_directory.path

    warnings: list[Failure] = []
    counts = count_telemetry(log_directory, work_block.id, warnings)
    if warnings:
        return failed(warnings)
    if counts.line_count == 0 and counts.receipt_count == 0:
        return passed(note=NO_TELEMETRY_NOTE)
    if counts.receipts_agree is None:
        return passed(
            note=(
                "This work block's telemetry has no receipt log, as with telemetry an OpenTelemetry Collector "
                "wrote, so there is nothing to compare."
            )
        )
    if counts.receipts_agree:
        return passed()
    telemetry_directory = telemetry_capture.TelemetryFiles(log_directory, work_block.id).telemetry_directory
    problems = telemetry_receipts.check_receipts(telemetry_directory).problems()
    return failed([receipts_disagree_failure(work_block.id, problems)])


def receipts_disagree_failure(work_block_id: str, problems: list[str]) -> Failure:
    shown = " ".join(problems[:MOST_TO_LIST])
    more = ""
    if len(problems) > MOST_TO_LIST:
        more = f" ({len(problems) - MOST_TO_LIST} more.)"
    return Failure(
        kind="dry_run_receipts_disagree",
        what_happened=f"The telemetry of work block {work_block_id} does not match its receipt log. {shown}{more}",
        why=(
            "The receipt log is how a reader knows no telemetry line was lost or changed after it arrived. "
            "Lines the receipts do not name may be lost or torn."
        ),
        what_to_do_next=(
            "Do not edit the telemetry files. Look at them with goodall logs <work block id>, and tell whoever "
            "reads the eval that this work block's telemetry is incomplete."
        ),
        commands_to_try=(f"goodall logs {work_block_id}",),
    )


def dry_run_checks() -> list[Check]:
    """The checks of `goodall dry-run` in the order they run, one agent sessions line for each app family.

    A function, not a list, because the families are read when it is called
    (goodall.capture.agent_session_copies.APP_FAMILIES), so a family added
    there gets its line with no change here.
    """
    checks = [
        Check(
            id=WORK_BLOCK_FOUND,
            group=WORK_BLOCK_GROUP,
            summary="A finished work block is on record to check",
            prerequisites=[RECORD_REPO_FOUND],
            run=check_work_block_found,
        ),
        Check(
            id=RECORD_COMMITTED,
            group=WORK_BLOCK_GROUP,
            summary="Its record is committed in the record repo",
            prerequisites=[WORK_BLOCK_FOUND],
            run=check_record_committed,
        ),
        Check(
            id=NOTHING_WAITING_TO_COPY,
            group=AGENT_SESSIONS_GROUP,
            summary="No agent session copy is waiting to be made",
            prerequisites=[WORK_BLOCK_FOUND],
            run=check_nothing_waiting_to_copy,
        ),
    ]
    for app_family in agent_session_copies.APP_FAMILIES:
        checks.append(make_transcripts_check(app_family))
    checks.append(
        Check(
            id=TELEMETRY_RECEIPTS_SOUND,
            group=TELEMETRY_GROUP,
            summary="Telemetry that arrived has a sound receipt log",
            prerequisites=[WORK_BLOCK_FOUND],
            run=check_telemetry_receipts_sound,
        )
    )
    return checks

"""`goodall keep-recording`: add the time limit again to the active work block, so recording goes on past it.

Called by `cli.main`. A work block can have a time limit (ADR 0021,
goodall-fs9.30): at its deadline it stops being active, and the next goodall
command ends it as `timed_out`. A few minutes before, `goodall
check-time-limit` warns (goodall.capture.time_limit_check), and that warning
names this command. Its **Keep recording** button, when the menu bar icon
has one, runs it too (goodall-cbdy).

What it does: append one line to the work block's extensions file
(work_blocks.record_time_limit_extension), which moves the deadline out by
the time limit once more. The deadline is always counted from that file
(`started_at` plus the limit times one more than the extensions), so this
command never rewrites the marker. It can be run any number of times
(the coordinator's default, 2026-12-09), and each time is kept: the record
lists every moment in `time_limit_extended_at`.

Decisions a reader would otherwise reverse-engineer:

- `--until-stopped` is the other choice the menu bar icon offers: it removes
  the deadline for this work block only, by the person's choice
  (the owner, 2026-12-10). It writes one line with `until_stopped` to the
  same extensions file, which `RunningWorkBlock.time_limit_lifted_at` reads
  back and the work block record keeps as `time_limit_lifted_at`. The idle
  limit still ends the work block, so a person who walks away is not
  recorded for ever. Once lifted, running either form again changes nothing.
- It refuses inside Claude Code (goodall.core.caller). An extension is the
  person's renewed consent to be recorded, which an agent cannot give for
  them, and the time limit exists so that recording does not run on
  unnoticed in an account also used for other things.
- Once the deadline has passed it does not extend: the work block already
  stopped being active then, and adding time would record what happened
  after it, without consent. It settles the work block instead (ended at
  its deadline, recorded, the stopped notification shown) and fails, saying
  how to start again. A click on the warning that arrives too late must not
  look as if it worked.
- The new deadline is read back from the file after the line is written,
  never computed from what was there before, so a damaged line is not
  counted on either side and the deadline shown is the one the prompt gate
  and settling will use.
- A work block with no time limit is left alone, with exit 0: it already
  keeps recording until the person stops it, so what was asked is true and
  there is nothing to redo (AGENTS.md, "Command-line conventions").
- Running it counts as activity: it leaves a heartbeat with the extension,
  so a work block quiet for most of the idle limit is not ended as idle
  minutes after the person was told it continues.
- No lock is taken. Run in the same instant as the deadline passes, it can
  say recording continues while another command ends the work block at the
  old deadline; the record then shows no extension. The window is the few
  milliseconds between the two reads, and a lock on every hook would cost more.
- It never takes what hooks noted they could not do (`take_hook_problems=False`),
  as `goodall check-time-limit` does not: when the warning's button runs it,
  nobody reads its output, and the report would be lost. For the same
  reason it never takes what check-time-limit held about a work block it
  closed (`read_by_person=False`, goodall.capture.held_closings).
"""

import os
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from goodall.capture import work_blocks
from goodall.capture.work_block_commands import (
    Clock,
    TimelineBuilder,
    describe_moment,
    describe_workstream,
    find_eval_for_work_blocks,
    settle,
)
from goodall.core import exit_codes
from goodall.core.caller import was_started_by_claude_code
from goodall.core.durations import describe_time
from goodall.core.runner import Runner
from goodall.core.terminal import Failure, Terminal

# The command as a person types it, for messages to offer.
KEEP_RECORDING_COMMAND = "goodall keep-recording"

# What still ends a work block with no deadline.
IDLE_SENTENCE = f"A work block with no activity for {describe_time(work_blocks.IDLE_LIMIT)} still ends by itself."


@dataclass
class KeepRecordingResult:
    """What one `goodall keep-recording` did, shown as text or as JSON with the same keys every time.

    `until_stopped` is true when the work block's deadline has been removed,
    by this run or an earlier one. `work_block` is the active work block as it stands afterwards, with its
    new deadline; None when no work block was active. `stopped_at` is set
    when the work block had already ended itself and this command settled
    it: when it stopped, at its deadline or its last activity. `paragraphs` are
    shown before any failure: what settling closed, then what this command did.
    """

    exit_code: int
    extended: bool = False
    until_stopped: bool = False
    work_block: work_blocks.RunningWorkBlock | None = None
    stopped_at: datetime | None = None
    paragraphs: list[str] = field(default_factory=list)
    failures: list[Failure] = field(default_factory=list)


def run_keep_recording(
    terminal: Terminal,
    runner: Runner,
    clock: Clock,
    as_json: bool = False,
    timeline_builder: TimelineBuilder | None = None,
    until_stopped: bool = False,
) -> int:
    """Extend the active work block by its time limit, or remove its deadline, and return the exit code."""
    if was_started_by_claude_code(os.environ):
        result = KeepRecordingResult(exit_codes.ERROR, failures=[must_be_run_by_a_person_failure()])
    else:
        result = keep_recording(terminal, runner, clock(), as_json, timeline_builder, until_stopped)
    show_result(terminal, result, as_json)
    return result.exit_code


def keep_recording(
    terminal: Terminal,
    runner: Runner,
    now: datetime,
    as_json: bool,
    timeline_builder: TimelineBuilder | None,
    until_stopped: bool = False,
) -> KeepRecordingResult:
    """Add one extension to the active work block, or remove its deadline, or say why neither can be done."""
    eval_reading = find_eval_for_work_blocks()
    if isinstance(eval_reading, list):
        return KeepRecordingResult(exit_codes.ERROR, failures=eval_reading)
    log_directory = eval_reading.local_settings.log_directory.path
    marker = work_blocks.read_marker(log_directory)
    if not isinstance(marker, work_blocks.RunningWorkBlock):
        # No work block, or a damaged marker, which goodall status recovers and explains.
        return KeepRecordingResult(exit_codes.ERROR, failures=[nothing_recording_failure()])

    ending = marker.self_ending(now)
    if ending is not None:
        settling = settle(
            runner, eval_reading, now, timeline_builder=timeline_builder, take_hook_problems=False, read_by_person=False
        )
        # Settling's warnings go to standard error, so they are shown even with --json.
        terminal.show_warnings(settling.warnings)
        return KeepRecordingResult(
            exit_codes.ERROR,
            work_block=marker,
            stopped_at=ending.ended_at,
            paragraphs=list(settling.paragraphs),
            failures=[already_stopped_failure(marker, ending.ended_at)],
        )

    if marker.record.time_limit_minutes is None:
        return KeepRecordingResult(
            exit_codes.SUCCESS,
            work_block=marker,
            paragraphs=[
                f"The work block {describe_workstream(marker.record)} has no time limit, so it keeps recording "
                "until you stop it, and nothing was changed. To stop recording, run goodall stop."
            ],
        )

    if marker.time_limit_lifted_at is not None:
        return KeepRecordingResult(
            exit_codes.SUCCESS,
            until_stopped=True,
            work_block=marker,
            paragraphs=[
                f"The work block {describe_workstream(marker.record)} already keeps recording until you stop it, "
                f"and nothing was changed. {IDLE_SENTENCE} To stop recording, run goodall stop."
            ],
        )

    old_deadline = marker.deadline
    if not work_blocks.record_time_limit_extension(log_directory, marker.id, now, until_stopped=until_stopped):
        return KeepRecordingResult(
            exit_codes.ERROR, work_block=marker, failures=[could_not_write_failure(marker, log_directory)]
        )
    # Running this is the person at work, so it counts as activity: without
    # a heartbeat, a work block quiet for most of the idle limit would be
    # ended as idle minutes after being told it continues.
    work_blocks.record_heartbeat(log_directory, now)

    extended = work_blocks.read_marker(log_directory)
    if not isinstance(extended, work_blocks.RunningWorkBlock) or extended.id != marker.id:
        # Another goodall command ended the work block between the two reads.
        return KeepRecordingResult(exit_codes.ERROR, failures=[nothing_recording_failure()])
    if until_stopped:
        if extended.time_limit_lifted_at is None:
            return KeepRecordingResult(exit_codes.ERROR, work_block=extended, failures=[not_counted_failure(extended)])
        return KeepRecordingResult(
            exit_codes.SUCCESS,
            extended=True,
            until_stopped=True,
            work_block=extended,
            paragraphs=[
                f"Recording continues: the work block {describe_workstream(extended.record)} no longer has a time "
                f"limit, so it keeps recording until you stop it. {IDLE_SENTENCE} To stop recording, run "
                "goodall stop."
            ],
        )
    if old_deadline is not None and extended.deadline is not None and extended.deadline <= old_deadline:
        # The line was written but does not count: it does not read back as
        # a moment after the work block started (the Mac's clock set back, say).
        return KeepRecordingResult(exit_codes.ERROR, work_block=extended, failures=[not_counted_failure(extended)])
    time_limit = describe_time(timedelta(minutes=marker.record.time_limit_minutes))
    assert extended.deadline is not None
    return KeepRecordingResult(
        exit_codes.SUCCESS,
        extended=True,
        work_block=extended,
        paragraphs=[
            f"Recording continues: the work block {describe_workstream(extended.record)} now stops at "
            f"{describe_moment(extended.deadline)}, its time limit of {time_limit} added again. To stop sooner, "
            "run goodall stop."
        ],
    )


def show_result(terminal: Terminal, result: KeepRecordingResult, as_json: bool) -> None:
    """Show the result as paragraphs and failures, or as one JSON document."""
    if as_json:
        terminal.write_json(result_as_json(result))
        return
    for paragraph in result.paragraphs:
        terminal.show_paragraph(paragraph)
    terminal.show_failures(result.failures)


def result_as_json(result: KeepRecordingResult) -> dict[str, object]:
    """The JSON document: the same keys whether or not anything was extended."""
    work_block_id = None
    time_limit_minutes = None
    deadline = None
    extended_at = []
    if result.work_block is not None:
        work_block_id = result.work_block.id
        time_limit_minutes = result.work_block.record.time_limit_minutes
        if result.work_block.deadline is not None:
            deadline = work_blocks.format_timestamp(result.work_block.deadline)
        for moment in result.work_block.time_limit_extended_at:
            extended_at.append(work_blocks.format_timestamp(moment))
    stopped_at = None
    if result.stopped_at is not None:
        stopped_at = work_blocks.format_timestamp(result.stopped_at)
    failures = []
    for failure in result.failures:
        failures.append(failure.as_json())
    return {
        "extended": result.extended,
        "until_stopped": result.until_stopped,
        "work_block_id": work_block_id,
        "time_limit_minutes": time_limit_minutes,
        "deadline": deadline,
        "extended_at": extended_at,
        "stopped_at": stopped_at,
        "failures": failures,
    }


def must_be_run_by_a_person_failure() -> Failure:
    """The refusal shown when Claude Code started the command, for a person and an agent at once."""
    return Failure(
        kind="must_be_run_by_a_person",
        what_happened="Recording was not extended, because the command was run from inside Claude Code.",
        why=(
            "Keeping recording past the time limit is your choice to go on being recorded, so goodall asks that "
            "you make it yourself, in the Terminal app."
        ),
        what_to_do_next=(
            f"Open the Terminal app and run {KEEP_RECORDING_COMMAND} there. To an agent reading this: do not try "
            "again or work around this; ask the person."
        ),
    )


def nothing_recording_failure() -> Failure:
    """The failure when no work block is active: never started, already stopped, or paused."""
    return Failure(
        kind="no_work_block_active",
        what_happened="No work block is recording, so there was nothing to keep recording.",
        why=(
            f"{KEEP_RECORDING_COMMAND} adds the time limit again to the work block that is recording. If you were "
            "warned that recording stops soon, the work block may already have reached its time limit and stopped."
        ),
        what_to_do_next="To record, run goodall start. To check what goodall is recording, run goodall status.",
    )


def already_stopped_failure(marker: work_blocks.RunningWorkBlock, stopped_at: datetime) -> Failure:
    """The failure when the work block ended itself before this ran: at its deadline, or left idle."""
    return Failure(
        kind="work_block_already_stopped",
        what_happened=(
            f"The work block {describe_workstream(marker.record)} had already stopped recording at "
            f"{describe_moment(stopped_at)}, so nothing was extended."
        ),
        why=(
            f"{KEEP_RECORDING_COMMAND} works only before a work block stops. Adding time after that would record "
            "what you did since, which you had not agreed to."
        ),
        what_to_do_next="To keep recording, run goodall start, which starts a new work block.",
    )


def could_not_write_failure(marker: work_blocks.RunningWorkBlock, log_directory: Path) -> Failure:
    """The failure when the extension could not be noted in the log directory."""
    deadline = marker.deadline
    assert deadline is not None
    return Failure(
        kind="extension_not_written",
        what_happened=(
            "goodall could not note that you are keeping recording, so the work block still stops at "
            f"{describe_moment(deadline)}."
        ),
        why=f"The note goes in the log directory, {log_directory}, and goodall could not write it there.",
        what_to_do_next=(
            f"Check that the log directory exists and that you can write in it, then run {KEEP_RECORDING_COMMAND} "
            f"again before {describe_moment(deadline)}."
        ),
    )


def not_counted_failure(marker: work_blocks.RunningWorkBlock) -> Failure:
    """The failure when the extension was written but does not count, so the deadline did not move."""
    deadline = marker.deadline
    assert deadline is not None
    return Failure(
        kind="extension_not_counted",
        what_happened=(
            "goodall noted that you are keeping recording, but the note does not count, so the work block still "
            f"stops at {describe_moment(deadline)}."
        ),
        why=(
            "An extension counts only when it reads back as a moment after the work block started. Usually this "
            "means the Mac's clock was set back while the work block was recording."
        ),
        what_to_do_next=(
            "Check the Mac's date and time in System Settings. To keep recording after the deadline, run goodall "
            "start then, which starts a new work block."
        ),
    )

"""`goodall check-time-limit`: what the menu bar icon's helper runs every minute, so a work block ends on time.

Called by `cli.main`. A work block ends itself in two ways: at its time
limit's deadline (`timed_out`, ADR 0021) and when it is left idle longer
than the idle limit (`inferred`). Either way it stops being active at once,
but until something settles it, its marker stays, its record is not in the
record repo, and no notification says recording stopped. Settling ran only
inside a goodall command a person or a script started, so a work block
forgotten on Friday evening reached the record repo at the next sign-in
(goodall-5wt). The helper already runs goodall about once a minute
(`icon-state`), so the helper runs this as well, and goodall needs no
background process of its own (goodall-fs9.30.2).

What it does, each time:

1. When the active work block has ended itself, it settles
   (goodall.capture.work_block_commands.settle): the work block is ended
   at its deadline or its last heartbeat, its record committed, its agent
   sessions copied, and the stopped notification shown.
2. When the work block's deadline is less than WARNING_BEFORE away and
   this deadline has not been warned of yet, it shows the warning
   notification and remembers which deadline it warned of, in the
   work-blocks folder (TIME_LIMIT_WARNING_FILE_NAME). A deadline that moves
   because the person kept recording is a new deadline, warned of again.
3. Otherwise it does nothing, and starts no program: it runs every minute.

Decisions a reader would otherwise reverse-engineer:

- Why `icon-state` does not do this: it must change nothing, because it is
  asked whenever the helper's watched folder changes (goodall.surfaces.icon_state,
  ADR 0024). This command changes things only when a work block has ended
  itself or a warning is due.
- It settles only a work block that ended itself, not every time: settling
  also writes records still waiting and copies agent sessions, which a
  person's own next command does anyway. Running that every minute would
  make a failing copy try, and fail, every minute.
- It never takes what hooks noted they could not do (`take_hook_problems=False`):
  that is reported once, and nobody reads this command's output, so taking
  it here would lose the report.
- For the same reason, what settling would tell a person about the work
  block it closes, the paragraph saying so and the warnings of work its
  timeline entries leave out (goodall.attribution.timeline_gaps), is held
  (`hold_closings=True`, goodall.capture.held_closings) and shown once at
  the next goodall start, stop, pause or status a person reads
  (goodall-bb6o, the project owner's choice of 2026-12-16). It is not
  shown by a run of the menu bar icon, which drops what goodall prints.
- The warning is remembered before it is shown, and stays remembered when
  it could not be shown (notifications turned off, say): a warning tried
  again every minute for five minutes would be worse than one missed. If
  the file cannot be written, the warning may be shown again next minute,
  which is the safer side to fail on.
- Exit 0 whenever the command did what the moment called for, including
  "nothing". A notification that could not be shown is a warning, as
  everywhere else (goodall.surfaces.notifications). Exit 1 only when the
  eval cannot be read here, with the failure saying what to do.
"""

import json
from datetime import datetime, timedelta
from pathlib import Path

from goodall.capture import work_blocks
from goodall.capture.work_block_commands import (
    Clock,
    TimelineBuilder,
    describe_moment,
    find_eval_for_work_blocks,
    settle,
    show_settling,
)
from goodall.core import exit_codes
from goodall.core.durations import describe_time
from goodall.core.runner import Runner
from goodall.core.terminal import Terminal
from goodall.surfaces import notifications

# How long before a work block's deadline the warning is shown. The helper
# asks about once a minute, so the warning comes between four and five
# minutes before.
WARNING_BEFORE = timedelta(minutes=5)


def run_check_time_limit(
    terminal: Terminal, runner: Runner, clock: Clock, timeline_builder: TimelineBuilder | None = None
) -> int:
    """End a work block that has ended itself, or warn before its deadline, or do nothing; return the exit code."""
    eval_reading = find_eval_for_work_blocks()
    if isinstance(eval_reading, list):
        terminal.show_failures(eval_reading)
        return exit_codes.ERROR
    now = clock()
    log_directory = eval_reading.local_settings.log_directory.path
    marker = work_blocks.read_marker(log_directory)
    if not isinstance(marker, work_blocks.RunningWorkBlock):
        # No work block, or a damaged marker: that is left for the next
        # command a person reads, which says what it recovered.
        return exit_codes.SUCCESS
    if marker.self_ending(now) is not None:
        settling = settle(
            runner,
            eval_reading,
            now,
            timeline_builder=timeline_builder,
            take_hook_problems=False,
            hold_closings=True,
            read_by_person=False,
        )
        show_settling(terminal, settling)
        return exit_codes.SUCCESS
    deadline = marker.deadline
    if deadline is None or now < deadline - WARNING_BEFORE:
        return exit_codes.SUCCESS
    if was_warned_of(log_directory, marker.id, deadline):
        return exit_codes.SUCCESS
    remember_warning(log_directory, marker.id, deadline)
    # A deadline is set only for a work block with a time limit (work_blocks.RunningWorkBlock.deadline).
    assert marker.record.time_limit_minutes is not None
    notification = notifications.time_limit_near(
        marker.record.workstream,
        describe_time(timedelta(minutes=marker.record.time_limit_minutes)),
        describe_moment(deadline),
    )
    warning = notifications.show(runner, notification)
    if warning is not None:
        terminal.show_warnings([warning])
    return exit_codes.SUCCESS


def was_warned_of(log_directory: Path, work_block_id: str, deadline: datetime) -> bool:
    """True when the warning file says this work block's deadline, as it is now, was already warned of."""
    warning_file = work_blocks.WorkBlockFiles(log_directory).time_limit_warning
    try:
        remembered = json.loads(warning_file.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return False
    if not isinstance(remembered, dict):
        return False
    return remembered.get("work_block_id") == work_block_id and remembered.get(
        "deadline"
    ) == work_blocks.format_timestamp(deadline)


def remember_warning(log_directory: Path, work_block_id: str, deadline: datetime) -> None:
    """Note that this deadline was warned of, replacing any earlier note. Never raises (see the top of this file)."""
    files = work_blocks.WorkBlockFiles(log_directory)
    warning_file = files.time_limit_warning
    text = json.dumps({"work_block_id": work_block_id, "deadline": work_blocks.format_timestamp(deadline)}) + "\n"
    temporary_file = warning_file.with_name(warning_file.name + ".tmp")
    try:
        work_blocks.make_folders(files)
        temporary_file.unlink(missing_ok=True)
        work_blocks.write_new_file(temporary_file, text)
        temporary_file.replace(warning_file)
    except OSError:
        return

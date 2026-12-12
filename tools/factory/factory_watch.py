"""The factory's live terminal view: `python3 tools/factory.py watch` (goodall-k6q).

Why this exists. The owner tunes the factory by watching it, and what they
tune for is flow and idle seats, failures and runaways, and routing. This
redraws one screen every few seconds, in a terminal or a tmux pane, so the
owner need not run `status` over and over.

Who calls it. `tools/factory.py watch`, typed by the owner. The view shows
and takes no commands: turning the factory on and off is the history page's
job, and what waits on the owner is shown with the command to type, not run.

Design decisions a reader would otherwise have to reverse-engineer:

- `gather` reads everything and `draw` is a pure function over what it
  returned, so a test can check a screen without a terminal and without
  Beads.
- One redraw reads Beads three times, in one snapshot (`factory_snapshot`, goodall-g6t.1), and the
  log once: the screen is from one moment, and a redraw does not slow the factory's own loop.
- The snapshot comes through a file every view shares (`factory_shared_snapshot`, goodall-055d), so
  many panes together read Beads about once in 10 seconds, not once each. The age line counts from when
  the file's snapshot was read, so STALE stays true whichever view read it.
- One line counts the ready issues, those in a queue and those waiting on
  the owner, made by `tools/factory/factory_backlog.py` from the snapshot's ready
  issues as the history page's section is, so the two agree.
- The seats and their queues come from `factory_runner.status()`, the data
  `status --json` prints, so the two never disagree.
- The first frame is drawn at once, from what costs nothing: whether the
  factory's tmux session exists and its run file. The read of Beads runs in a
  background thread (`factory_refresher`), and the screen fills in when it
  ends, so the owner never looks at a blank terminal and Ctrl-C always
  answers (goodall-g6t.2).
- A read that fails (Beads is busy, for example) keeps the last good screen,
  under a line that says the read failed and when it will be tried again.
  The view never exits on a failure: it is left running in a pane for hours.
- What waits on the owner is the list `factory.py waiting` prints, from
  `factory_owner`. Gathering it asks GitHub, so the view shows the list the
  factory saved in the last minute and gathers it only when that is older
  (`factory_owner.list_shown_by_watch`). A due calibration is added after
  it, as the next thing the owner has to do.
- What each working session did last is read from the end of its output file at every redraw, not at
  every read of Beads (`factory_activity`, goodall-g6t.5), so a step shows within a second and costs
  no `bd` call. A session with no output for ten minutes is listed among the failures as quiet.
- A session "close to the limit" is one past five hours: the factory asks
  for a handoff at three hours and again at six, and stops the session half
  an hour after that.
"""

from __future__ import annotations

import calendar
import functools
import os
import sys
import time
from collections.abc import Callable
from pathlib import Path

import factory_activity
import factory_backlog
import factory_calibration
import factory_changes
import factory_owner
import factory_refresher
import factory_router
import factory_runner
import factory_shared_snapshot
import factory_snapshot
import factory_usage
import seat

SECONDS_BETWEEN_REDRAWS = 5
# How often the screen is made again from the last read, so a clock on it (how long a session has run) moves.
SECONDS_BETWEEN_CLOCK_REDRAWS = 1.0
# Data older than this is marked stale on the screen (goodall-g6t.4).
STALE_AFTER_SECONDS = 15
CLOSE_TO_THE_LIMIT_SECONDS = 5 * 60 * 60
CLEAR_THE_SCREEN = "\x1b[H\x1b[2J"
# How often the wait for a read wakes, so the wait never holds up Ctrl-C.
SECONDS_BETWEEN_CHECKS_ON_A_READ = 0.1

READING_BEADS = "Reading Beads. The seats, their queues and what waits on you appear here when the read ends."

# The events of this run that are failures, as `factory_runner` writes them to the log.
FAILED_ATTEMPT = "issue_settled"
STOPPED_AT_THE_LIMIT = "session_stopped"


def failures_in_this_run(run_started_at: str, entries: list[dict[str, object]]) -> list[str]:
    """One sentence for each failed attempt and each session stopped at the limit in the run going now."""
    sentences: list[str] = []
    if not run_started_at:
        return sentences
    for entry in entries:
        if entry.get("kind") != "event" or entry.get("run") != run_started_at:
            continue
        if entry.get("event") == FAILED_ATTEMPT and entry.get("outcome") == "failed":
            sentences.append(
                f"{entry.get('seat')}: attempt {entry.get('attempt')} failed at {entry.get('issue_id')}"
                f" ({entry.get('reason')})"
            )
        elif entry.get("event") == STOPPED_AT_THE_LIMIT:
            sentences.append(f"{entry.get('seat')}: stopped at the limit, after six hours")
    return sentences


def gather(signature: Callable[[], object] | None = None) -> dict[str, object]:
    """Everything one screen shows. Raises a problem when Beads cannot be read.

    With the factory's `signature` (`factory_changes`) the snapshot comes through the file every view shares
    (`factory_shared_snapshot`), and `read_at` is when it was really read. With none, Beads is read here and now.
    """
    read_at = time.time()
    if signature is None:
        snapshot = factory_snapshot.take()
    else:
        shared = factory_shared_snapshot.take(factory_runner.factory_folder(), signature)
        snapshot = shared.snapshot
        read_at = shared.read_at
    current = factory_runner.status(snapshot)
    run_started_at = factory_runner.run_started_at()
    return {
        "read_at": read_at,
        "sessions_folder": factory_runner.factory_folder() / "sessions",
        "status": current,
        "unrouted": len(factory_router.unassigned_ready_issues(snapshot.ready)),
        "parked": count_parked(snapshot.ready),
        "ready": factory_backlog.one_line(snapshot.ready, factory_backlog.current_triage_labels()),
        "failures": failures_in_this_run(run_started_at, snapshot.log_entries),
        "waiting": factory_owner.list_shown_by_watch(snapshot),
        "calibration_due": factory_calibration.is_due(snapshot.log_entries),
    }


def count_parked(ready_issues: list[dict[str, object]]) -> int:
    """How many ready issues carry the `parked` label, which the factory leaves for the owner."""
    parked = 0
    for issue in ready_issues:
        if factory_runner.PARKED in factory_runner.labels_of(issue):
            parked += 1
    return parked


def working_sessions(view: dict[str, object]) -> dict[str, str]:
    """The session each working seat runs, by seat key."""
    current = view["status"]
    assert isinstance(current, dict)
    sessions: dict[str, str] = {}
    for one_seat in current["seats"]:
        if one_seat["state"] == factory_runner.WORKING:
            sessions[str(one_seat["seat"])] = str(one_seat.get("session") or "")
    return sessions


def started_at_epoch(one_seat: dict[str, object]) -> float | None:
    """When a seat's session started, in seconds since the epoch, or None when it cannot be read."""
    try:
        return float(calendar.timegm(time.strptime(str(one_seat["started_at"]), "%Y-%m-%dT%H:%M:%SZ")))
    except ValueError:
        return None


def quiet_lines(view: dict[str, object]) -> list[str]:
    """One sentence for each working session that has written nothing for `QUIET_AFTER_SECONDS`."""
    activities = view.get("activity") or {}
    assert isinstance(activities, dict)
    now = float(view.get("now") or time.time())  # type: ignore[arg-type]
    current = view["status"]
    assert isinstance(current, dict)
    lines: list[str] = []
    for one_seat in current["seats"]:
        activity = activities.get(one_seat["seat"])
        if one_seat["state"] != factory_runner.WORKING or activity is None:
            continue
        sentence = factory_activity.quiet_in_words(str(one_seat["seat"]), activity, started_at_epoch(one_seat), now)
        if sentence:
            lines.append(sentence)
    return lines


def lines_for_the_limit(seats: list[dict[str, object]]) -> list[str]:
    lines: list[str] = []
    for one_seat in seats:
        if one_seat["state"] != factory_runner.WORKING or not one_seat["started_at"]:
            continue
        if factory_runner.seconds_since(str(one_seat["started_at"])) > CLOSE_TO_THE_LIMIT_SECONDS:
            lines.append(f"{one_seat['seat']}: running close to the limit, for {seat_age(one_seat)}")
    return lines


def seat_age(one_seat: dict[str, object]) -> str:
    return factory_runner.how_long_since(str(one_seat["started_at"]))


def waits_on_the_owner(view: dict[str, object]) -> list[str]:
    """What waits on the owner, each with the step to take: `factory.py waiting`'s list, then a due calibration."""
    waiting = view["waiting"]
    assert isinstance(waiting, factory_owner.WaitingList)
    lines: list[str] = []
    shown, rest = factory_owner.loudest(factory_owner.owner_items(waiting))
    for item in shown:
        lines.append(f"{item.what} Next: {item.next_step}")
    if rest:
        lines.append(f"+{len(rest)} more: {factory_runner.COMMAND} waiting")
    if view["calibration_due"]:
        lines.append(f"A calibration is due: {factory_runner.COMMAND} calibrate")
    lines += waiting.warnings
    return lines


# The seat table's columns, in characters. Two spaces between columns; the last step takes what is left of 80.
SEAT_WIDTH = 12
STATE_WIDTH = 9
ISSUE_WIDTH = 15
ELAPSED_WIDTH = 6
ATTEMPT_WIDTH = 3
QUEUE_WIDTH = 5
SCREEN_WIDTH = 80

# What a problem state is called in the state column, where the seat's own state would hide it.
QUIET = "quiet"
LIMIT = "limit"
RED = "31"
GREEN = "32"
YELLOW = "33"
DIM = "2"


def use_color() -> bool:
    """Color only on a terminal, and never when NO_COLOR is set to anything (https://no-color.org)."""
    return sys.stdout.isatty() and not os.environ.get("NO_COLOR")


def colored(text: str, code: str, color: bool) -> str:
    return f"\x1b[{code}m{text}\x1b[0m" if color else text


def fit(text: str, width: int) -> str:
    """The text cut to `width` characters, with an ellipsis where it was cut."""
    if len(text) <= width:
        return text
    return text[: max(0, width - 1)] + "\u2026"


def compact_elapsed(started_at: str) -> str:
    """ "2h05m" or "45m" since a time in the seat command's format, or "" when it cannot be read."""
    if not started_at or factory_runner.how_long_since(started_at) == "":
        return ""
    minutes = int(factory_runner.seconds_since(started_at) // 60)
    hours, minutes = divmod(minutes, 60)
    if hours == 0:
        return f"{minutes}m"
    return f"{hours}h{minutes:02d}m"


def state_word(one_seat: dict[str, object], problem_seats: dict[str, str]) -> str:
    """What the state column says: a problem's name when the seat has one, else the seat's own state."""
    key = str(one_seat["seat"])
    if key in problem_seats:
        return problem_seats[key]
    state = str(one_seat["state"])
    if state == factory_runner.FREE and one_seat["queue_length"] == 0:
        return "idle"
    return state


# Lower sorts first, so the seats that need a look are at the top.
SORT_ORDER = ["skipped", "to settle", QUIET, LIMIT, "working", "held", "waiting", "free", "idle"]


def sort_key(word: str) -> int:
    return SORT_ORDER.index(word) if word in SORT_ORDER else len(SORT_ORDER)


def problem_seats_in(view: dict[str, object]) -> dict[str, str]:
    """The working seats that are quiet or close to the limit, by seat key, with the word for the column."""
    current = view["status"]
    assert isinstance(current, dict)
    problems: dict[str, str] = {}
    for one_seat in current["seats"]:
        key = str(one_seat["seat"])
        if lines_for_the_limit([one_seat]):
            problems[key] = LIMIT
    for sentence in quiet_lines(view):
        key = sentence.split(":")[0]
        problems.setdefault(key, QUIET)
    return problems


def word_color(word: str) -> str:
    if word in ("skipped", "to settle", QUIET, LIMIT):
        return RED
    if word == "working":
        return GREEN
    if word in ("held", "waiting"):
        return YELLOW
    return DIM


def counter_lines(view: dict[str, object], failure_count: int) -> list[str]:
    """Counters across the top: seats by state, then the issues, then this run's failures."""
    current = view["status"]
    assert isinstance(current, dict)
    seats = current["seats"]
    assert isinstance(seats, list)
    tally = {"working": 0, "idle": 0, "held": 0, "skipped": 0}
    queued = 0
    for one_seat in seats:
        queued += int(one_seat["queue_length"])
        word = state_word(one_seat, {})
        if word in tally:
            tally[word] += 1
        elif word == "to settle":
            tally["working"] += 1
    return [
        f"Seats    {tally['working']} working  {tally['idle']} idle  {tally['held']} held  {tally['skipped']} skipped",
        f"Issues   {queued} queued  {view['unrouted']} unrouted  {view.get('parked', 0)} parked",
        f"Failures {failure_count} in this run",
    ]


def seat_table(view: dict[str, object], color: bool) -> list[str]:
    """A header and one row per seat: state, issue, elapsed, attempt, queue length, last step. Problems first."""
    current = view["status"]
    assert isinstance(current, dict)
    problem_seats = problem_seats_in(view)
    rows: list[tuple[int, str, dict[str, object], str]] = []
    for one_seat in current["seats"]:
        word = state_word(one_seat, problem_seats)
        rows.append((sort_key(word), str(one_seat["seat"]), one_seat, word))
    rows.sort(key=lambda row: (row[0], row[1]))

    gap = "  "
    fixed = SEAT_WIDTH + STATE_WIDTH + ISSUE_WIDTH + ELAPSED_WIDTH + ATTEMPT_WIDTH + QUEUE_WIDTH + 6 * len(gap)
    step_width = SCREEN_WIDTH - fixed
    header = gap.join(
        [
            "SEAT".ljust(SEAT_WIDTH),
            "STATE".ljust(STATE_WIDTH),
            "ISSUE".ljust(ISSUE_WIDTH),
            "TIME".rjust(ELAPSED_WIDTH),
            "TRY".rjust(ATTEMPT_WIDTH),
            "QUEUE".rjust(QUEUE_WIDTH),
            "LAST STEP",
        ]
    )
    lines = [header]
    activities = view.get("activity") or {}
    assert isinstance(activities, dict)
    now = float(view.get("now") or time.time())  # type: ignore[arg-type]
    for _, key, one_seat, word in rows:
        issue = ""
        elapsed = ""
        attempt = ""
        last_step = ""
        if one_seat["state"] in (factory_runner.WORKING, factory_runner.TO_SETTLE):
            issues = one_seat["issues"]
            issue = str(issues[0]["issue_id"]) if issues else "none yet"  # type: ignore[index]
            elapsed = compact_elapsed(str(one_seat["started_at"]))
            attempt = str(one_seat["attempts"])
        activity = activities.get(key)
        if one_seat["state"] == factory_runner.WORKING and activity is not None:
            last_step = factory_activity.last_step_in_words(activity, now).removeprefix("last: ")
        if one_seat["state"] == factory_runner.HELD and one_seat["held_since"]:
            last_step = "by the owner"
        padded_word = word.ljust(STATE_WIDTH)
        row = gap.join(
            [
                fit(key, SEAT_WIDTH).ljust(SEAT_WIDTH),
                colored(padded_word, word_color(word), color),
                fit(issue, ISSUE_WIDTH).ljust(ISSUE_WIDTH),
                elapsed.rjust(ELAPSED_WIDTH),
                attempt.rjust(ATTEMPT_WIDTH),
                str(one_seat["queue_length"]).rjust(QUEUE_WIDTH),
                fit(last_step, step_width),
            ]
        )
        lines.append(row.rstrip())
    return lines


def draw(view: dict[str, object], color: bool = False) -> str:
    """The screen for what `gather` returned. Pure, so a test can check it.

    `color` is decided by the caller (`use_color`): a state word is colored only when it is true. The
    word is always there, so a screen without color loses nothing (goodall-g6t.6.2).
    """
    current = view["status"]
    assert isinstance(current, dict)
    seats = current["seats"]
    assert isinstance(seats, list)

    lines = [running_line(bool(current["running"]), str(current["run_started_at"]))]
    lines.append("")
    problems = list(view["failures"]) + quiet_lines(view) + lines_for_the_limit(seats)  # type: ignore[call-overload]
    lines += counter_lines(view, len(problems))
    usage = current.get("usage")
    if isinstance(usage, dict) and usage["paused"]:
        lines.append("Usage    " + factory_usage.pause_sentence(usage))
    elif isinstance(usage, dict) and usage["utilization"] is not None:
        lines.append(f"Usage    {factory_usage.percent(float(usage['utilization']))} of the week's window")
    lines.append("")
    lines += seat_table(view, color)
    lines.append("")
    lines.append(str(view["ready"]))
    lines.append("")
    if problems:
        lines.append("Failures in this run")
        for problem in problems:
            lines.append("  " + problem)
    else:
        lines.append("Failures in this run: none")

    lines.append("")
    waiting = waits_on_the_owner(view)
    if waiting:
        lines.append("Waiting on you")
        for sentence in waiting:
            lines.append("  " + sentence)
    else:
        lines.append("Waiting on you: nothing")
    on_seats = factory_owner.seat_items(view["waiting"])  # type: ignore[arg-type]
    if on_seats:
        lines.append("")
        lines.append("Waiting on a seat")
        for item in on_seats:
            lines.append("  " + item.what)
    return "\n".join(lines) + "\n"


def running_line(running: bool, run_started_at: str) -> str:
    if running:
        return f"The factory is running. This run started at {run_started_at}."
    return f"The factory is not running. Turn it on from its history page, or with `{factory_runner.COMMAND} start`."


def frame() -> str:
    """The screen before the first read of Beads ends, from what costs nothing to learn."""
    running = factory_runner.tmux_session_exists(factory_runner.LOOP_TMUX_SESSION)
    return running_line(running, factory_runner.run_started_at()) + "\n\n" + READING_BEADS + "\n"


def clock(seconds_since_the_epoch: float) -> str:
    return time.strftime("%H:%M:%S", time.localtime(seconds_since_the_epoch))


def age_line(read_at: float, now: float) -> str:
    """The first line of every screen: when the data was read, and how long ago, counted from `now`.

    Past `STALE_AFTER_SECONDS` it says STALE, so the owner can tell a quiet factory from a view whose
    reader has stopped (goodall-g6t.4).
    """
    seconds = max(0, int(now - read_at))
    line = f"As of {clock(read_at)}, {seconds} s ago"
    if seconds > STALE_AFTER_SECONDS:
        line += "  STALE: the view has not read the factory lately"
    return line


def with_activity(view: dict[str, object], now: float) -> dict[str, object]:
    """The view with what each working session wrote last, read from the end of its output file now.

    It is read at every redraw, not at every read of Beads, so a step shows within a second of being
    written, and it starts no `bd` (goodall-g6t.5).
    """
    folder = view.get("sessions_folder")
    if not isinstance(folder, Path):
        return view
    activity = factory_activity.read_activities(folder, working_sessions(view))
    return {**view, "activity": activity, "now": now}


def screen_for(
    latest: factory_refresher.Latest[dict[str, object]],
    first_frame: str,
    seconds_between_redraws: int,
    now: float | None = None,
    color: bool = False,
) -> str:
    """The screen after a read ends: what it read, or the last good screen under a line saying it failed.

    The age line comes first in both, from the time of the last good read, so it keeps counting while a
    read fails and the rest of the last snapshot stays on screen.
    """
    now = time.time() if now is None else now
    if not latest.failure and latest.value is not None and latest.read_at is not None:
        return age_line(latest.read_at, now) + "\n" + draw(with_activity(latest.value, now), color)
    failed_at = clock(latest.failed_at or time.time())
    lines = [
        f"The last read failed at {failed_at}: {latest.failure}",
        f"Trying again in {seconds_between_redraws} seconds.",
    ]
    if latest.value is None or latest.read_at is None:
        return "\n".join(lines) + "\n\n" + first_frame
    lines.append(f"What follows was read at {clock(latest.read_at)}.")
    return (
        age_line(latest.read_at, now) + "\n" + "\n".join(lines) + "\n\n" + draw(with_activity(latest.value, now), color)
    )


def show(screen: str, interactive: bool) -> None:
    if interactive:
        screen = CLEAR_THE_SCREEN + screen
    sys.stdout.write(screen)
    sys.stdout.flush()


def watch(redraws: int, seconds_between_redraws: int) -> int:
    """Draw the frame at once, then draw again whenever the screen's text differs, `redraws` times, or
    until interrupted when it is 0.

    A `ChangeWatcher` asks for a read when Beads or the factory's files change, and on a heartbeat
    (goodall-g6t.3). Once a second the screen is made again from the last read, which costs no `bd` call, and
    it is written only when its text differs from what is shown: a still factory does not flicker, and a
    clock that moves (how long a session has run) still shows. A failed read is tried again after
    `seconds_between_redraws`.
    """
    interactive = sys.stdout.isatty()
    signature = factory_changes.signature_of_the_factory()
    refresher = factory_refresher.Refresher(
        functools.partial(gather, signature),
        (seat.SeatProblem, factory_runner.RunnerProblem),
        read_at_of=lambda view: float(view["read_at"]),  # type: ignore[arg-type]
    )
    changes = factory_changes.ChangeWatcher(refresher, signature, seconds_before_a_retry=seconds_between_redraws)
    drawn = 0
    try:
        first_frame = frame()
        show(first_frame, interactive)
        shown = first_frame
        changes.start()
        reads_seen = 0
        last_made = float("-inf")
        while redraws == 0 or drawn < redraws:
            refresher.wait_for_a_read_after(reads_seen, SECONDS_BETWEEN_CHECKS_ON_A_READ)
            latest = refresher.latest()
            if latest.reads_finished == 0:
                continue
            if latest.reads_finished == reads_seen and time.monotonic() - last_made < SECONDS_BETWEEN_CLOCK_REDRAWS:
                continue
            reads_seen = latest.reads_finished
            last_made = time.monotonic()
            screen = screen_for(latest, first_frame, seconds_between_redraws, color=use_color())
            if screen != shown:
                show(screen, interactive)
                shown = screen
                drawn += 1
    except KeyboardInterrupt:
        pass
    finally:
        changes.stop()
    return 0

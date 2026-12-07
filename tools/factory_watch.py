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
- One line counts the ready issues, those in a queue and those waiting on
  the owner, made by `tools/factory_backlog.py` as the history page's
  section is, so the two agree.
- The seats and their queues come from `factory_runner.status()`, the data
  `status --json` prints, so the two never disagree.
- A redraw that fails (Beads is busy, for example) draws a line that says so
  and tries again next time. The view never exits on a failure: it is left
  running in a pane for hours.
- A session "close to the limit" is one past five hours: the factory asks
  for a handoff at three hours and again at six, and stops the session half
  an hour after that.
"""

from __future__ import annotations

import json
import sys
import time

import factory_backlog
import factory_calibration
import factory_log
import factory_router
import factory_runner
import seat

SECONDS_BETWEEN_REDRAWS = 5
CLOSE_TO_THE_LIMIT_SECONDS = 5 * 60 * 60
CLEAR_THE_SCREEN = "\x1b[H\x1b[2J"

# The events of this run that are failures, as `factory_runner` writes them to the log.
FAILED_ATTEMPT = "issue_settled"
STOPPED_AT_THE_LIMIT = "session_stopped"


def failures_in_this_run(run_started_at: str) -> list[str]:
    """One sentence for each failed attempt and each session stopped at the limit in the run going now."""
    sentences: list[str] = []
    if not run_started_at:
        return sentences
    for entry in factory_log.read_entries():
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


def parked_issues() -> list[dict[str, str]]:
    """The issues the factory parked for the owner, by id and title."""
    output = seat.bd_or_problem(["list", "--label", factory_runner.PARKED, "--json", "--limit", "0"])
    parked: list[dict[str, str]] = []
    for issue in json.loads(output):
        if issue.get("status") == "closed":
            continue
        parked.append({"issue_id": str(issue.get("id")), "issue_title": str(issue.get("title") or "")})
    return parked


def gather() -> dict[str, object]:
    """Everything one screen shows. Raises a problem when Beads cannot be read."""
    current = factory_runner.status()
    run_started_at = factory_runner.run_started_at()
    return {
        "status": current,
        "unrouted": len(factory_router.unassigned_ready_issues()),
        "ready": factory_backlog.one_line(factory_backlog.ready_issues(), factory_backlog.current_triage_labels()),
        "failures": failures_in_this_run(run_started_at),
        "parked": parked_issues(),
        "calibration_due": factory_calibration.is_due(),
    }


def seat_line(one_seat: dict[str, object]) -> str:
    key = one_seat["seat"]
    state = one_seat["state"]
    if state == factory_runner.WORKING:
        taken = factory_runner.issues_in_words(one_seat["issues"])  # type: ignore[arg-type]
        elapsed = factory_runner.how_long_since(str(one_seat["started_at"]))
        line = f"{key}: working on {taken} for {elapsed}, attempt {one_seat['attempts']}"
        if one_seat["handoff_asked"]:
            line += ", asked to hand off"
        return line
    if state == factory_runner.TO_SETTLE:
        return f"{key}: its session has ended and the next pass will settle it"
    if state == factory_runner.HELD:
        line = f"{key}: held, not started by the factory"
        if one_seat["held_since"]:
            line += f", since {one_seat['held_since']}"
        return line
    if state == factory_runner.SKIPPED:
        return f"{key}: skipped until you look"
    if state == factory_runner.WAITING:
        return f"{key}: waiting, its last session took nothing from the queue"
    if one_seat["queue_length"] == 0:
        return f"{key}: idle, free with an empty queue"
    return f"{key}: free"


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


def waits_on_the_owner(view: dict[str, object], seats: list[dict[str, object]]) -> list[str]:
    """What waits on the owner, each with the command to type."""
    lines: list[str] = []
    for issue in view["parked"]:  # type: ignore[attr-defined]
        lines.append(
            f'{issue["issue_id"]} ("{issue["issue_title"]}") is parked after failed attempts: '
            f"bd show {issue['issue_id']}"
        )
    for one_seat in seats:
        if one_seat["state"] == factory_runner.SKIPPED:
            lines.append(
                f"{one_seat['seat']} is skipped until you look: {factory_runner.COMMAND} looked {one_seat['seat']}"
            )
    if view["calibration_due"]:
        lines.append(f"A calibration is due: {factory_runner.COMMAND} calibrate")
    return lines


def draw(view: dict[str, object]) -> str:
    """The screen for what `gather` returned. Pure, so a test can check it."""
    current = view["status"]
    assert isinstance(current, dict)
    seats = current["seats"]
    assert isinstance(seats, list)

    lines: list[str] = []
    if current["running"]:
        lines.append(f"The factory is running. This run started at {current['run_started_at']}.")
    else:
        lines.append(
            f"The factory is not running. Turn it on from its history page, or with `{factory_runner.COMMAND} start`."
        )

    lines.append("")
    lines.append("Seats")
    for one_seat in seats:
        lines.append("  " + seat_line(one_seat))
        for queued_issue in one_seat["queue"]:
            lines.append(f"      {queued_issue['issue_id']}  {queued_issue['issue_title']}")
    lines.append("")
    lines.append(str(view["ready"]))
    lines.append(f"Ready and not yet routed: {view['unrouted']}")

    lines.append("")
    problems = list(view["failures"]) + lines_for_the_limit(seats)  # type: ignore[call-overload]
    if problems:
        lines.append("Failures in this run")
        for problem in problems:
            lines.append("  " + problem)
    else:
        lines.append("Failures in this run: none")

    lines.append("")
    waiting = waits_on_the_owner(view, seats)
    if waiting:
        lines.append("Waiting on you")
        for sentence in waiting:
            lines.append("  " + sentence)
    else:
        lines.append("Waiting on you: nothing")
    return "\n".join(lines) + "\n"


def one_redraw(seconds_between_redraws: int) -> str:
    """One screen, or a line that says the redraw failed and that it will be tried again."""
    try:
        return draw(gather())
    except (seat.SeatProblem, factory_runner.RunnerProblem) as problem:
        return f"Could not redraw: {problem}\nTrying again in {seconds_between_redraws} seconds.\n"


def watch(redraws: int, seconds_between_redraws: int) -> int:
    """Redraw `redraws` times, or until interrupted when it is 0."""
    drawn = 0
    interactive = sys.stdout.isatty()
    try:
        while redraws == 0 or drawn < redraws:
            screen = one_redraw(seconds_between_redraws)
            if interactive:
                screen = CLEAR_THE_SCREEN + screen
            sys.stdout.write(screen)
            sys.stdout.flush()
            drawn += 1
            if redraws == 0 or drawn < redraws:
                time.sleep(seconds_between_redraws)
    except KeyboardInterrupt:
        pass
    return 0

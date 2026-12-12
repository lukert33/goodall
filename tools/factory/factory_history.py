"""The factory's history page: each run's events in order, served from this Mac.

Why this exists. The owner tunes the factory (ADR 0035) by reading what it
did: which sessions ran, how each was settled, what failed, what was parked.
The log holds all of that as entries (`tools/factory/factory_log.py`), but reading
JSON comments in Beads is slow. This module turns the entries into one
HTML page and serves it.

Who calls it. `python3 tools/factory.py view` serves the page until it is
stopped. Above the runs, the page counts the ready issues and says why so
few are in a queue; that section is made by `tools/factory/factory_backlog.py`.
The functions that make the page are pure: they take the log's entries, a
lookup of issue details and the ready issues, and return text, so a test
needs no server for the page's content. The same server serves the page
where the owner marks the router's decisions, at /marks
(`tools/factory/factory_marking.py`). The history page also says whether the
factory is on, with one button to start or stop it (goodall-gt7), and shows
the factory's settings now and those each run started with (goodall-xko,
`tools/factory/factory_settings_view.py`).

Design decisions a reader would otherwise have to reverse-engineer:

- The page is served and is not a file, because the owner acts from it:
  marking the router's decisions, and turning the factory on and off.
- The button runs `factory_runner.start` and `factory_runner.stop`, the same
  code as `factory.py start` and `factory.py stop`, and shows what the command
  would have printed, a refusal included. It posts to / itself and is answered
  with the page, not a redirect, so a reload sends the post again: the page
  therefore offers a plain link to itself wherever it says to look again.
  Two clicks at once are run one after the other, because the server answers
  each request in a thread of its own and two starts at once would race.
  A stale page can send start while a run is going; start then refuses, as
  the command does, and the page says so. Start and stop are the only
  actions the page takes besides marking: every other one stays a typed
  command. The button is the owner's to click; ADR 0035's notes say an
  agent's own permission checks refuse to turn the factory on.
- The server listens on 127.0.0.1 only, and refuses a request whose Host or
  Origin header is not its own address. Without that, a web page open in
  the same browser could make requests to it (DNS rebinding, cross-site
  posts). A form posted to it must carry its own Origin: every current
  browser sends one with a post, so a post without one is refused rather
  than trusted. It holds and needs no credentials.
- Issue titles and pull request links come from Beads, never from the log,
  so a retitled issue shows its title as of the last read.
- A request never waits for Beads (goodall-g6t.2). The server starts reading
  as it starts, keeps its last good read in memory (`factory_refresher`),
  and answers from it, saying how old it is. Before the first read ends, the
  page is its frame with the switch, and reloads itself. The switch is read
  live on every request, because it costs nothing and a start or stop changes it.
- The page is pushed to, not reloaded (goodall-g6t.3). One `ChangeWatcher`
  (`factory_changes`) asks for a read when Beads or the factory's files change,
  and every 30 seconds, however many tabs are open, and the snapshot it reads comes through
  the file every factory view shares (`factory_shared_snapshot`, goodall-055d). Each tab opens one server-sent
  event stream at /events, which sends the whole `live` box of the page after each
  read, and the page script swaps it in unless the owner is part way through a
  form. A request no longer starts a read. The stream obeys the same Host and Origin
  checks as the page and is a request to this Mac's own loopback address, which ADR 0011
  allows. A browser that reconnects is sent the current page at once.
- "Waited to start" is an upper bound. The log does not record when a seat
  became free with work, so the page counts the time from the run's start,
  or from a session's end, to the seat's next session start. A seat with
  nothing to do is counted as waiting too.
- Standard library only, plain HTML made by Python, no build step.
"""

from __future__ import annotations

import calendar
import functools
import html
import json
import sys
import threading
import time
import urllib.parse
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import factory_activity
import factory_backlog
import factory_changes
import factory_marking
import factory_owner
import factory_refresher
import factory_runner
import factory_settings_view
import factory_shared_snapshot
import factory_snapshot
import seat

# The most a posted form may hold. A form of marks is a few kilobytes.
LARGEST_FORM_IN_BYTES = 1_000_000

# A page takes the query string's values; a form takes the posted fields. Each returns the page to show.
Page = Callable[[dict[str, str]], str]
Form = Callable[[dict[str, str]], str]
# A stream gives the text of a server-sent event stream, a piece at a time, and waits between pieces.
Stream = Callable[[], Iterator[str]]

# What the page says before the first read of Beads ends. Tests look for it to know the page is filled in.
READING_BEADS = "Reading Beads. The runs, the queues and what waits on you appear here when the read ends."

# The most the stream stays silent: a comment line this often keeps the connection from being closed as idle.
SECONDS_BETWEEN_KEEP_ALIVE_LINES = 15
# How often the stream looks at the working sessions' output files, which is what bounds how soon a step shows.
SECONDS_BETWEEN_ACTIVITY_READS = 1.0

# The program that `start` puts in tmux. The page starts the loop exactly as the command does.
FACTORY_COMMAND = Path(__file__).resolve().parent.parent / "factory.py"  # the front door the owner types

# Held while start or stop runs, so two clicks at once cannot both pass start's "already running" check.
SWITCH_LOCK = threading.Lock()

# The entries that tell the story of a run, in the order a person reads them.
EVENT_NAMES_SHOWN = (
    "run_started",
    "run_stop_asked",
    "session_started",
    "issue_taken",
    "issue_settled",
    "issue_parked",
    "waits_for_owner",
    "session_ended",
    "session_stopped",
    "seat_skipped",
    "owner_looked",
)


@dataclass
class IssueDetails:
    title: str
    pull_request_url: str


@dataclass
class RunTotals:
    issues_done: int = 0
    failed_attempts: int = 0
    parked: int = 0
    sent_back: int = 0
    seconds_waited_to_start: int = 0
    session_seconds: list[int] = field(default_factory=list)


@dataclass
class Run:
    started_at: str  # "" for passes made by hand with `tick`
    stopped_at: str = ""
    # The settings its run_started event recorded, keyed by constant name. None when the event is from
    # before runs recorded their settings; `has_run_started` is False when the log has no such event.
    settings: dict[str, object] | None = None
    has_run_started: bool = False
    entries: list[dict[str, object]] = field(default_factory=list)
    totals: RunTotals = field(default_factory=RunTotals)


def seconds_between(earlier: str, later: str) -> int:
    """Seconds from one UTC time like 2026-12-07T09:00:00Z to another, never below zero."""
    try:
        # timegm reads the struct as UTC. mktime would read it as local time, which is an hour off
        # across a daylight saving change.
        start = calendar.timegm(time.strptime(earlier, "%Y-%m-%dT%H:%M:%SZ"))
        end = calendar.timegm(time.strptime(later, "%Y-%m-%dT%H:%M:%SZ"))
    except ValueError:
        return 0
    return max(0, int(end - start))


def local_time_of(utc_time: str) -> str:
    """A UTC stamp like 2026-12-07T09:00:00Z in the owner's local time: the time alone when it is today,
    the date and time otherwise. A stamp that cannot be read is returned as it is."""
    try:
        seconds = calendar.timegm(time.strptime(utc_time, "%Y-%m-%dT%H:%M:%SZ"))
    except ValueError:
        return utc_time
    shown = time.localtime(seconds)
    if time.strftime("%Y-%m-%d", shown) == time.strftime("%Y-%m-%d"):
        return time.strftime("%H:%M:%S", shown)
    return time.strftime("%Y-%m-%d %H:%M:%S", shown)


def duration_in_words(seconds: int) -> str:
    hours, remainder = divmod(seconds, 3600)
    minutes = remainder // 60
    if hours and minutes:
        return f"{hours} h {minutes} min"
    if hours:
        return f"{hours} h"
    if minutes:
        return f"{minutes} min"
    return f"{seconds} s"


def group_into_runs(entries: list[dict[str, object]]) -> list[Run]:
    """Split the log into runs, newest first, each with its events in the order they happened."""
    runs_by_start: dict[str, Run] = {}
    for entry in entries:
        is_event = entry.get("kind") == "event" and entry.get("event") in EVENT_NAMES_SHOWN
        is_send_back = entry.get("kind") == "send_back"
        if not (is_event or is_send_back):
            continue
        started_at = str(entry.get("run") or "")
        if started_at not in runs_by_start:
            runs_by_start[started_at] = Run(started_at=started_at)
        run = runs_by_start[started_at]
        run.entries.append(entry)
        if entry.get("event") == "run_stop_asked":
            run.stopped_at = str(entry.get("at") or "")
        if entry.get("event") == "run_started":
            run.has_run_started = True
            recorded = entry.get("settings")
            run.settings = recorded if isinstance(recorded, dict) else None

    runs = list(runs_by_start.values())
    for run in runs:
        run.totals = totals_for(run)
    runs.sort(key=lambda run: run.started_at, reverse=True)
    return runs


def totals_for(run: Run) -> RunTotals:
    totals = RunTotals()
    seat_free_since: dict[str, str] = {}
    for entry in run.entries:
        event = entry.get("event")
        seat_key = str(entry.get("seat") or "")
        at = str(entry.get("at") or entry.get("decided_at") or "")
        if entry.get("kind") == "send_back":
            totals.sent_back += 1
        elif event == "issue_settled" and entry.get("outcome") == "succeeded":
            totals.issues_done += 1
        elif event == "issue_settled":
            totals.failed_attempts += 1
        elif event == "issue_parked":
            totals.parked += 1
        elif event == "session_started":
            free_since = seat_free_since.get(seat_key) or run.started_at or at
            totals.seconds_waited_to_start += seconds_between(free_since, at)
        elif event == "session_ended":
            seat_free_since[seat_key] = at
            totals.session_seconds.append(seconds_between(str(entry.get("started_at") or at), at))
    return totals


def setting_in_words(kind: str, value: object) -> str:
    """A setting's value as the owner reads it: a duration in hours, minutes and seconds, or as it is."""
    if kind == factory_settings_view.SECONDS and isinstance(value, int):
        words = duration_in_words(value)
        leftover_seconds = value % 60
        if 60 <= value < 3600 and leftover_seconds:
            words += f" {leftover_seconds} s"
        return words
    return str(value)


def settings_in_html() -> str:
    """The factory's settings as the code holds them now, each with the constant that sets it."""
    now = factory_settings_view.settings_now()
    rows: list[str] = []
    for setting in factory_settings_view.SETTINGS:
        value = now[setting.constant]
        label = html.escape(setting.label)
        value_in_words = html.escape(setting_in_words(setting.kind, value))
        set_by = f"<code>{html.escape(setting.file)}</code>: <code>{html.escape(setting.constant)}</code>"
        rows.append(f"<tr><td>{label}</td><td>{value_in_words}</td><td>{set_by}</td></tr>")
    return (
        '<section class="settings"><h2>Settings</h2>'
        "<p>What the factory runs with now, read from the code. A setting is changed by editing its constant "
        "in a pull request the owner merges; a run that is going keeps what it started with.</p>"
        "<table><tr><th>Setting</th><th>Now</th><th>Set by</th></tr>" + "".join(rows) + "</table></section>"
    )


def recorded_settings_in_html(recorded: dict[str, object]) -> str:
    """The settings a run started with: first what differs from now, then every one, folded away."""
    now = factory_settings_view.settings_now()
    changed: list[str] = []
    every_one: list[str] = []
    for constant, value in recorded.items():
        setting = factory_settings_view.setting_named(constant)
        if setting is None:
            words = f"{constant}: {value} (no longer a setting)"
            changed.append(words)
            every_one.append(words)
            continue
        words = f"{setting.label}: {setting_in_words(setting.kind, value)}"
        every_one.append(words)
        if now[constant] != value:
            changed.append(f"{words} (now {setting_in_words(setting.kind, now[constant])})")
    if changed:
        summary = "This run started with settings that differ from now: " + "; ".join(changed) + "."
    else:
        summary = "This run started with the settings shown above."
    items = "".join(f"<li>{html.escape(words)}</li>" for words in every_one)
    return (
        f'<p class="run-settings">{html.escape(summary)}</p>'
        f"<details><summary>Every setting this run started with</summary><ul>{items}</ul></details>"
    )


def link_to_issue(issue_id: str, details: dict[str, IssueDetails]) -> str:
    """An issue's id and title, with its pull request linked when it has one."""
    if not issue_id:
        return ""
    known = details.get(issue_id)
    text = html.escape(issue_id)
    if known is None:
        return text
    text += " (" + html.escape(known.title) + ")"
    if known.pull_request_url.startswith("https://"):
        text += f' <a href="{html.escape(known.pull_request_url, quote=True)}">pull request</a>'
    return text


def sentence_for(entry: dict[str, object]) -> str:
    """What happened, in words, naming the seat."""
    event = str(entry.get("event") or entry.get("kind"))
    feedback = entry.get("feedback")
    feedback_count = len(feedback) if isinstance(feedback, list) else 0
    seat_key = str(entry.get("seat") or "")
    labels = {
        "run_started": "The run started",
        "run_stop_asked": "The owner asked the run to stop",
        "session_started": f"A session started for the {seat_key} seat",
        "issue_taken": f"The {seat_key} seat took an issue (attempt {entry.get('attempt')})",
        "issue_settled": f"The {seat_key} seat's attempt {entry.get('attempt')} {entry.get('outcome')}",
        "issue_parked": f"Parked for the owner after failed attempts by the {seat_key} seat",
        "waits_for_owner": f"A pull request by the {seat_key} seat waits for the owner to decide",
        "session_ended": f"The {seat_key} seat's session ended"
        + (" (stopped)" if entry.get("was_stopped") else "")
        + (", handoff note left" if entry.get("left_a_handoff_note") else ", no handoff note"),
        "session_stopped": f"The {seat_key} seat's session was stopped after six hours",
        "seat_skipped": f"The {seat_key} seat is skipped until the owner looks",
        "owner_looked": f"The owner looked at the {seat_key} seat",
        "send_back": f"Sent back to the {seat_key} seat with {feedback_count} piece(s) of feedback",
    }
    sentence = labels.get(event, event)
    reason = entry.get("reason")
    if reason:
        sentence += f": {reason}"
    return sentence


LANE_LABEL_WIDTH = 110
LANE_WIDTH = 760
LANE_HEIGHT = 30

# The row of small bars above the runs: how many runs, and the size of each bar.
RECENT_RUNS_SHOWN = 10
RECENT_BAR_SPACING = 96
RECENT_BAR_HEIGHT = 60

# The longest the first load's page building may take on a log three times today's size, with no Beads call
# (goodall-g6t.6.4; the owner may overrule the number).
FIRST_LOAD_LIMIT_IN_SECONDS = 2.0

# What each session bar says, so the outcome never rests on color alone: the word is drawn in the bar,
# and the fill of a bad outcome is a hatch pattern as well as a color.
OUTCOME_FILLS = {
    "done": "#cfe8cf",
    "failed": "url(#hatch-failed)",
    "parked": "url(#hatch-failed)",
    "waits for owner": "url(#hatch-waiting)",
    "stopped": "url(#hatch-failed)",
    "ended, nothing settled": "#e6e6e6",
    "running": "#d6e4f7",
}


@dataclass
class SessionBar:
    seat: str
    started_at: str
    ended_at: str
    outcome: str
    issue_id: str


def outcome_of(seat_entries: list[dict[str, object]], ended: dict[str, object] | None) -> tuple[str, str]:
    """The outcome word and the issue for one session, from what its seat's entries said while it ran."""
    outcome = ""
    issue_id = ""
    for entry in seat_entries:
        event = entry.get("event")
        if event == "issue_settled":
            outcome = "done" if entry.get("outcome") == "succeeded" else "failed"
            issue_id = str(entry.get("issue_id") or "")
        elif event == "issue_parked":
            outcome = "parked"
            issue_id = str(entry.get("issue_id") or "")
        elif event == "waits_for_owner" and outcome != "parked":
            outcome = "waits for owner"
            issue_id = str(entry.get("issue_id") or "")
    if ended is None:
        return "running", issue_id
    if ended.get("event") == "session_stopped" or ended.get("was_stopped"):
        return "stopped", issue_id
    return outcome or "ended, nothing settled", issue_id


def sessions_in(run: Run) -> list[SessionBar]:
    """Pair each session_started with the same seat's next session_ended or session_stopped."""
    bars: list[SessionBar] = []
    open_starts: dict[str, int] = {}
    last_at = ""
    for entry in run.entries:
        at = str(entry.get("at") or entry.get("decided_at") or "")
        last_at = max(last_at, at)
    for position, entry in enumerate(run.entries):
        if entry.get("event") != "session_started":
            continue
        seat = str(entry.get("seat") or "")
        open_starts[seat] = position
        started_at = str(entry.get("at") or "")
        ended: dict[str, object] | None = None
        between: list[dict[str, object]] = []
        for later in run.entries[position + 1 :]:
            if str(later.get("seat") or "") != seat:
                continue
            if later.get("event") in ("session_started", "session_ended", "session_stopped"):
                if later.get("event") != "session_started":
                    ended = later
                break
            between.append(later)
        outcome, issue_id = outcome_of(between, ended)
        ended_at = str(ended.get("at") or last_at) if ended else last_at
        bars.append(SessionBar(seat, started_at, ended_at, outcome, issue_id))
    return bars


def timeline_in_html(run: Run) -> str:
    """One run drawn as inline SVG: a lane per seat, a bar per session, empty gaps where a seat waited.

    Time runs left to right over the run's span. A run that logged no session has no timeline.
    """
    bars = sessions_in(run)
    if not bars:
        return ""
    span_start = min(bar.started_at for bar in bars)
    span_end = max(bar.ended_at for bar in bars)
    span_seconds = max(1, seconds_between(span_start, span_end))
    seats: list[str] = []
    for bar in bars:
        if bar.seat not in seats:
            seats.append(bar.seat)
    height = LANE_HEIGHT * len(seats)
    parts = [
        f'<svg role="img" aria-label="Sessions of each seat during the run" width="{LANE_LABEL_WIDTH + LANE_WIDTH}" '
        f'height="{height}" viewBox="0 0 {LANE_LABEL_WIDTH + LANE_WIDTH} {height}">'
        '<defs><pattern id="hatch-failed" width="6" height="6" patternUnits="userSpaceOnUse" '
        'patternTransform="rotate(45)"><rect width="6" height="6" fill="#f3c9c9"/>'
        '<line x1="0" y1="0" x2="0" y2="6" stroke="#b00020" stroke-width="2"/></pattern>'
        '<pattern id="hatch-waiting" width="6" height="6" patternUnits="userSpaceOnUse">'
        '<rect width="6" height="6" fill="#f7e7b8"/><circle cx="3" cy="3" r="1.2" fill="#8a6100"/></pattern></defs>'
    ]
    for lane_number, lane_seat in enumerate(seats):
        top = lane_number * LANE_HEIGHT
        parts.append(
            f'<g class="lane"><text x="0" y="{top + 19}" font-size="13">{html.escape(lane_seat)}</text>'
            f'<line x1="{LANE_LABEL_WIDTH}" y1="{top + LANE_HEIGHT - 1}" x2="{LANE_LABEL_WIDTH + LANE_WIDTH}" '
            f'y2="{top + LANE_HEIGHT - 1}" stroke="#ddd"/>'
        )
        for bar in bars:
            if bar.seat != lane_seat:
                continue
            left = LANE_LABEL_WIDTH + LANE_WIDTH * seconds_between(span_start, bar.started_at) / span_seconds
            width = max(3.0, LANE_WIDTH * seconds_between(bar.started_at, bar.ended_at) / span_seconds)
            seconds = seconds_between(bar.started_at, bar.ended_at)
            issue = f", {bar.issue_id}" if bar.issue_id else ""
            title = f"{lane_seat}: {bar.outcome}{issue}, {duration_in_words(seconds)}"
            parts.append(
                f'<g class="session"><title>{html.escape(title)}</title>'
                f'<rect x="{left:.1f}" y="{top + 4}" width="{width:.1f}" height="{LANE_HEIGHT - 9}" '
                f'fill="{OUTCOME_FILLS.get(bar.outcome, "#e6e6e6")}" stroke="#555"/>'
                f'<svg x="{left:.1f}" y="{top + 4}" width="{width:.1f}" height="{LANE_HEIGHT - 9}">'
                f'<text x="3" y="14" font-size="11" stroke="#fff" stroke-width="3" paint-order="stroke">'
                f"{html.escape(bar.outcome)}</text></svg></g>"
            )
        parts.append("</g>")
    parts.append("</svg>")
    return "".join(parts)


def is_failure(entry: dict[str, object]) -> bool:
    event = entry.get("event")
    if event == "issue_settled":
        return entry.get("outcome") != "succeeded"
    return event in ("issue_parked", "seat_skipped", "session_stopped")


def run_title(run: Run) -> str:
    return f"Run started {local_time_of(run.started_at)}" if run.started_at else "Passes made by hand (no run)"


def totals_in_words(run: Run) -> str:
    totals = run.totals
    return (
        f"Issues done: {totals.issues_done}. Failed attempts: {totals.failed_attempts}. "
        f"Parked: {totals.parked}. Sent back: {totals.sent_back}."
    )


def run_in_html(run: Run, details: dict[str, IssueDetails]) -> str:
    totals = run.totals
    title = f"Run started {local_time_of(run.started_at)}" if run.started_at else "Passes made by hand (no run)"
    stopped = f"stopped {local_time_of(run.stopped_at)}" if run.stopped_at else "no stop recorded"
    average = ""
    if totals.session_seconds:
        average = f", each session took {', '.join(duration_in_words(s) for s in totals.session_seconds)}"
    settings = ""
    if run.has_run_started and run.settings is None:
        settings = "<p>This run did not record its settings: it started before runs recorded them.</p>"
    elif run.settings is not None:
        settings = recorded_settings_in_html(run.settings)
    rows: list[str] = []
    for entry in reversed(run.entries):
        at = str(entry.get("at") or entry.get("decided_at") or "")
        issue_id = str(entry.get("issue_id") or "")
        row_class = "failure" if is_failure(entry) else "event"
        rows.append(
            '<tr class="{row_class}"><td>{at}</td><td>{seat}</td><td>{what}</td><td>{issue}</td></tr>'.format(
                row_class=row_class,
                at=html.escape(local_time_of(at)),
                seat=html.escape(str(entry.get("seat") or "")),
                what=html.escape(sentence_for(entry)),
                issue=link_to_issue(issue_id, details),
            )
        )
    return (
        f"<section><h2>{html.escape(title)}</h2><p>{html.escape(stopped)}</p>"
        f'<p class="totals">Issues done: {totals.issues_done}. Failed attempts: {totals.failed_attempts}. '
        f"Parked: {totals.parked}. Sent back: {totals.sent_back}. "
        f"Time seats waited to start (upper bound): {duration_in_words(totals.seconds_waited_to_start)}"
        f"{html.escape(average)}.</p>"
        + settings
        + timeline_in_html(run)
        + "<table><tr><th>When</th><th>Seat</th><th>What happened</th><th>Issue</th></tr>"
        + "".join(rows)
        + "</table></section>"
    )


def older_run_in_html(run: Run) -> str:
    """An older run, folded: its title and totals show, and its body is fetched from /run when first opened.

    The body is left out of the page and of the stream, so a long log costs the first load only a line a run
    (goodall-g6t.6.4). The page's script keeps which are open and what was fetched, because the fragment
    must stay equal between reads and so cannot carry that state.
    """
    return (
        f'<details class="older-run" data-started-at="{html.escape(run.started_at)}">'
        f"<summary><strong>{html.escape(run_title(run))}</strong>: {html.escape(totals_in_words(run))}</summary>"
        '<div class="run-body">Loading the run&hellip;</div></details>'
    )


def run_outcome(run: Run) -> str:
    """One word for how a run went, drawn under its bar: failed when any attempt failed or was parked."""
    if run.totals.failed_attempts or run.totals.parked:
        return "failed"
    if run.totals.issues_done:
        return "done"
    return "ended, nothing settled"


def run_seconds(run: Run) -> int:
    """How long a run lasted: to its stop, or else to its last entry."""
    last = ""
    for entry in run.entries:
        last = max(last, str(entry.get("at") or entry.get("decided_at") or ""))
    return seconds_between(run.started_at, run.stopped_at or last) if run.started_at else 0


def recent_runs_in_html(runs: list[Run]) -> str:
    """The last runs as small bars, oldest at the left: height for length, fill for outcome, a label under each.

    The outcome is a word under the bar and a hatch on a bad one, so it never rests on color alone.
    """
    shown = list(reversed(runs[:RECENT_RUNS_SHOWN]))
    if not shown:
        return ""
    longest = max(1, max(run_seconds(run) for run in shown))
    width = RECENT_BAR_SPACING * len(shown)
    total_height = RECENT_BAR_HEIGHT + 34
    parts = [
        f'<svg role="img" aria-label="The last runs: height is how long each lasted" width="{width}" '
        f'height="{total_height}" viewBox="0 0 {width} {total_height}">'
        '<defs><pattern id="hatch-failed" width="6" height="6" patternUnits="userSpaceOnUse" '
        'patternTransform="rotate(45)"><rect width="6" height="6" fill="#f3c9c9"/>'
        '<line x1="0" y1="0" x2="0" y2="6" stroke="#b00020" stroke-width="2"/></pattern></defs>'
    ]
    for position, run in enumerate(shown):
        outcome = run_outcome(run)
        seconds = run_seconds(run)
        bar_height = max(3.0, RECENT_BAR_HEIGHT * seconds / longest)
        left = position * RECENT_BAR_SPACING
        day = run.started_at[:10] if run.started_at else "by hand"
        title = (
            f"{local_time_of(run.started_at) if run.started_at else 'By hand'}: {outcome}, {duration_in_words(seconds)}"
        )
        parts.append(
            f'<g class="run-bar"><title>{html.escape(title)}</title>'
            f'<rect x="{left + 4}" y="{RECENT_BAR_HEIGHT - bar_height:.1f}" width="{RECENT_BAR_SPACING - 10}" '
            f'height="{bar_height:.1f}" fill="{OUTCOME_FILLS.get(outcome, "#e6e6e6")}" stroke="#555"/>'
            f'<text x="{left + 4}" y="{RECENT_BAR_HEIGHT + 14}" font-size="11">{html.escape(day)}</text>'
            f'<text x="{left + 4}" y="{RECENT_BAR_HEIGHT + 28}" font-size="11">{html.escape(outcome)}</text></g>'
        )
    parts.append("</svg>")
    return "".join(parts)


def older_run_by_address(entries: list[dict[str, object]], details: dict[str, IssueDetails], started_at: str) -> str:
    """The whole of one run, for the page to put in its folded place. Says so when the log has no such run."""
    for run in group_into_runs(entries):
        if run.started_at == started_at:
            return run_in_html(run, details)
    return "<p>There is no run with that start time in the log.</p>"


def switch_in_html(running: bool, started_at: str, stopping: bool, notice: tuple[str, bool] | None) -> str:
    """Whether the factory is on, and the one button that turns it the other way.

    `notice` is (what start or stop printed, whether it worked). A refusal is
    shown in full, because it says what to do next.
    """
    parts = ['<section class="switch"><h2>The factory</h2>']
    if notice is not None:
        words, worked = notice
        parts.append(f'<pre class="notice {"done" if worked else "refused"}">{html.escape(words)}</pre>')
    if running and stopping:
        parts.append(
            "<p>The factory is stopping: its loop ends within a few seconds. "
            '<a href="/">Look again</a> to start it once it has.</p>'
        )
    elif running:
        since = f" This run started at {html.escape(started_at)}." if started_at else ""
        parts.append(
            f"<p>The factory is on.{since}</p>"
            '<form method="post" action="/"><button name="action" value="stop">Stop the factory</button></form>'
            "<p>No new agent session starts. Each agent session still running finishes the issue it has in hand, "
            "takes no other, and hands off.</p>"
        )
    else:
        parts.append(
            "<p>The factory is off.</p>"
            '<form method="post" action="/"><button name="action" value="start">Start the factory</button></form>'
            "<p>Once a minute it routes ready issues to seats and starts each free seat whose queue is not empty.</p>"
        )
    parts.append(
        f"<p>The same from a terminal: <code>{factory_runner.COMMAND} start</code> and "
        f"<code>{factory_runner.COMMAND} stop</code>.</p></section>"
    )
    return "".join(parts)


def current_switch(notice: tuple[str, bool] | None = None) -> str:
    """The switch as the factory is now: on while its loop's tmux session exists."""
    running = factory_runner.tmux_session_exists(factory_runner.LOOP_TMUX_SESSION)
    try:
        started_at = factory_runner.run_started_at()
        stopping = factory_runner.stop_was_asked_for()
    except factory_runner.RunnerProblem:
        # Not inside goodall's repository: the factory cannot be on, and start will say why.
        started_at, stopping = "", False
    return switch_in_html(running, started_at, stopping, notice)


def start_or_stop(fields: dict[str, str]) -> tuple[str, bool]:
    """Run start or stop as the command does, and return (what it printed, whether it worked)."""
    action = fields.get("action", "")
    try:
        with SWITCH_LOCK:
            if action == "start":
                return factory_runner.start(FACTORY_COMMAND), True
            if action == "stop":
                return factory_runner.stop(), True
    except (factory_runner.RunnerProblem, seat.SeatProblem) as problem:
        # The same refusals `factory.py` prints; a Beads failure says what to do about Beads.
        return str(problem), False
    return (
        "This page starts and stops the factory, and nothing else. "
        f"Every other action is a `{factory_runner.COMMAND}` command.",
        False,
    )


# A fixed port, so the history page has an address known in advance and a
# click on a factory notification can open it (goodall-vb3r). No other tool
# on the owner's Mac is known to use it; `view --port` picks another.
DEFAULT_PORT = 8744
# The id of the "Waiting on you" heading, so a link can open the page there.
WAITING_ON_YOU_ANCHOR = "waiting-on-you"


def owner_rows_in_html(items: list[factory_owner.WaitingItem]) -> str:
    rows = ""
    for item in items:
        rows += f"<tr><td>{html.escape(item.what)}</td><td><code>{html.escape(item.next_step)}</code></td></tr>"
    return rows


def waiting_in_html(waiting: list[factory_owner.WaitingItem]) -> str:
    """What waits on the owner, at the top of the page (goodall-5t1), then what waits on a seat (goodall-3cf).

    The three loudest rows show with their command; the rest sit in one fold (goodall-g6t.6.1).
    """
    for_the_owner = [item for item in waiting if item.waiting_on == "owner"]
    for_seats = [item for item in waiting if item.waiting_on != "owner"]
    if not for_the_owner:
        page = f'<h2 id="{WAITING_ON_YOU_ANCHOR}">Waiting on you</h2>' + "<p>Nothing waits on you.</p>"
    else:
        shown, rest = factory_owner.loudest(for_the_owner)
        page = (
            f'<h2 id="{WAITING_ON_YOU_ANCHOR}">Waiting on you</h2>'
            + "<table><tr><th>What</th><th>Next step</th></tr>"
            + owner_rows_in_html(shown)
            + "</table>"
        )
        if rest:
            page += (
                f"<details><summary>{len(rest)} more waiting on you</summary>"
                + "<table>"
                + owner_rows_in_html(rest)
                + "</table></details>"
            )
    if for_seats:
        page += "<h2>Waiting on a seat</h2><ul>"
        for item in for_seats:
            page += f"<li>{html.escape(item.what)}</li>"
        page += "</ul>"
    return page


def head_in_html(reload_itself: bool) -> str:
    """The page's head and the start of its body. A page drawn before the first read ends reloads itself
    with a plain request, never by posting a form again.
    """
    reload = '<meta http-equiv="refresh" content="2;url=/">' if reload_itself else ""
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Factory history</title>'
        + reload
        + "<style>body{font-family:system-ui,sans-serif;margin:2rem auto;max-width:80rem;padding:0 1rem}"
        "table{border-collapse:collapse;width:100%}td,th{border-bottom:1px solid #ccc;padding:.3rem;"
        "text-align:left;vertical-align:top}td:first-child{white-space:nowrap}.totals{font-weight:600}"
        ".side-by-side{display:flex;flex-wrap:wrap;gap:2rem}.wide{flex:3 1 36rem}.narrow{flex:1 1 18rem}"
        ".counts td,.counts th{text-align:right}.counts th:first-child{text-align:left}"
        ".counts td.total{font-weight:600}.counts details ul{text-align:left;font-weight:400;padding-left:1rem}"
        ".narrow ul{list-style:none;padding-left:1rem}"
        ".settings td:nth-child(2){white-space:nowrap}"
        "tr.event td{font-size:.85em;color:#444}tr.failure td{font-weight:600}"
        "tr.failure td:first-child{border-left:4px solid #b00020}"
        ".switch{border:1px solid #ccc;padding:0 1rem;margin-bottom:1rem}"
        ".notice{padding:.5rem;border:2px solid;white-space:pre-wrap;font-family:inherit}"
        ".age.stale{color:#b00020;font-weight:600}.connection.down{color:#b00020;font-weight:600}"
        ".quiet{color:#b00020;font-weight:600}#activity ol{margin:.3em 0 .8em;font-size:.9em}"
        ".notice.done{border-color:#2a7a2a}.notice.refused{border-color:#b00020}</style>" + "</head><body>"
    )


def fragment_in_html(
    entries: list[dict[str, object]],
    details: dict[str, IssueDetails],
    ready_issues: list[dict[str, object]] | None = None,
    triage_labels: list[factory_backlog.TriageLabel] | None = None,
    switch: str = "",
    waiting: list[factory_owner.WaitingItem] | None = None,
) -> str:
    """What the stream replaces: the switch, what waits on the owner, the settings, the ready issues and
    the queues (goodall-l28), then each run. Nothing in it depends on the time it is made, so two
    fragments made from one read are equal and the stream sends the page only when it changed.

    `switch` is the start/stop box. `ready_issues` and `waiting` are None when they could not be
    gathered, and then their sections are left out.
    """
    runs = group_into_runs(entries)
    body = ""
    for position, run in enumerate(runs):
        body += run_in_html(run, details) if position == 0 else older_run_in_html(run)
    body = body or "<p>The factory has not logged any run yet.</p>"
    waiting_section = ""
    if waiting is not None:
        waiting_section = waiting_in_html(waiting)
    backlog = ""
    if ready_issues is not None:
        backlog = factory_backlog.section_in_html(ready_issues, entries, triage_labels or [])
    return (
        switch
        + waiting_section
        + settings_in_html()
        + backlog
        + '<h2>Runs, newest first</h2><p><a href="/marks">Mark the router\'s decisions</a>.</p>'
        + recent_runs_in_html(runs)
        + body
    )


def page_in_html(
    entries: list[dict[str, object]],
    details: dict[str, IssueDetails],
    ready_issues: list[dict[str, object]] | None = None,
    triage_labels: list[factory_backlog.TriageLabel] | None = None,
    switch: str = "",
    waiting: list[factory_owner.WaitingItem] | None = None,
    age: str = "",
    script: str = "",
    activity: str = "",
) -> str:
    """The whole page: the fragment inside the `live` box that the stream replaces, under the page's title.

    `age` says how old the read is, and sits outside the box so that the stream's replacement of the box
    never needs to rewrite it. `script` is what opens the stream; a page made for a test or a caller that
    wants the page as it is this moment has none.
    """
    fragment = fragment_in_html(entries, details, ready_issues, triage_labels, switch, waiting)
    return (
        head_in_html(reload_itself=False)
        + "<h1>Factory history</h1>"
        + age
        + '<div id="activity">'
        + activity
        + "</div>"
        + '<div id="live">'
        + fragment
        + "</div>"
        + script
        + "</body></html>"
    )


def issue_details_for(
    entries: list[dict[str, object]], issues: dict[str, dict[str, object]]
) -> dict[str, IssueDetails]:
    """Look up each issue the entries name in `issues`, every issue Beads holds (`factory_snapshot`).

    An issue Beads does not hold is left out, and shows as its id.
    """
    details: dict[str, IssueDetails] = {}
    for entry in entries:
        issue_id = str(entry.get("issue_id") or "")
        if not issue_id or issue_id in details:
            continue
        issue = issues.get(issue_id)
        if issue is None:
            continue
        details[issue_id] = IssueDetails(
            title=str(issue.get("title") or ""), pull_request_url=str(issue.get("external_ref") or "")
        )
    return details


def values_of(encoded: str) -> dict[str, str]:
    """A query string or a posted form, as one value for each name. A name given twice keeps its last value."""
    values: dict[str, str] = {}
    for name, value in urllib.parse.parse_qsl(encoded, keep_blank_values=True):
        values[name] = value
    return values


def make_handler(
    own_addresses: Callable[[], set[str]],
    pages: dict[str, Page],
    forms: dict[str, Form],
    streams: dict[str, Stream] | None = None,
) -> type[BaseHTTPRequestHandler]:
    """The request handler. `own_addresses` is the set of Host values this server answers to."""

    class Handler(BaseHTTPRequestHandler):
        def refuse(self, status: int, why: str) -> None:
            body = why.encode()
            self.send_response(status)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def show(self, page: str) -> None:
            body = page.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            # Another page may not show this one inside itself, where a click could save a mark unseen.
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Security-Policy", "frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def send_stream(self, stream: Stream) -> None:
            """Answer with server-sent events until the browser goes away. The Host and Origin checks have
            already passed. The thread is this request's own, so waiting here holds up nothing else.
            """
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Security-Policy", "frame-ancestors 'none'")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            try:
                for piece in stream():
                    self.wfile.write(piece.encode())
                    self.wfile.flush()
            except OSError:
                return  # the tab was closed, or the laptop slept: the browser reconnects by itself

        def from_another_page(self, origin_required: bool) -> bool:
            """Refuse a request for another host or from another page, and say whether it was refused."""
            if self.headers.get("Host", "") not in own_addresses():
                self.refuse(403, "Refused: this page answers only to its own address.")
                return True
            origin = self.headers.get("Origin")
            if origin is None and not origin_required:
                return False
            if origin is None or origin.replace("http://", "", 1) not in own_addresses():
                self.refuse(403, "Refused: this request came from another page.")
                return True
            return False

        def do_GET(self) -> None:
            if self.from_another_page(origin_required=False):
                return
            path, _separator, query = self.path.partition("?")
            stream = (streams or {}).get(path)
            if stream is not None:
                self.send_stream(stream)
                return
            page = pages.get(path)
            if page is None:
                self.refuse(
                    404,
                    "There is the history page, at /, its event stream, at /events, a run, at /run, "
                    "and the marks page, at /marks.",
                )
                return
            self.show(page(values_of(query)))

        def do_POST(self) -> None:
            if self.from_another_page(origin_required=True):
                return
            form = forms.get(self.path.partition("?")[0])
            if form is None:
                self.refuse(405, "This page is read only.")
                return
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = -1
            if not 0 <= length <= LARGEST_FORM_IN_BYTES:
                self.refuse(400, "Refused: the form is missing its length or is too large.")
                return
            self.show(form(values_of(self.rfile.read(length).decode("utf-8", errors="replace"))))

        def log_message(self, format: str, *arguments: object) -> None:
            # The page holds nothing secret, but the owner's terminal is not a request log.
            return

    return Handler


def make_server(
    port: int, pages: dict[str, Page], forms: dict[str, Form], streams: dict[str, Stream] | None = None
) -> ThreadingHTTPServer:
    """A server on 127.0.0.1 only. Port 0 picks a free one."""
    holder: list[ThreadingHTTPServer] = []

    def own_addresses() -> set[str]:
        actual_port = holder[0].server_address[1]
        return {f"127.0.0.1:{actual_port}", f"localhost:{actual_port}"}

    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(own_addresses, pages, forms, streams))
    holder.append(server)
    return server


@dataclass
class PageData:
    """What one read of Beads gives the history page. `waiting` is None when it could not be gathered."""

    entries: list[dict[str, object]]
    details: dict[str, IssueDetails]
    ready: list[dict[str, object]]
    triage_labels: list[factory_backlog.TriageLabel]
    waiting: list[factory_owner.WaitingItem] | None
    # The seats as `factory_runner.status` gives them, and where their sessions' output files are: what the
    # working seats' activity is read from, once a second, with no `bd` call (goodall-g6t.5).
    seats: list[dict[str, object]] = field(default_factory=list)
    sessions_folder: Path | None = None


def activity_in_html(data: PageData | None, now: float) -> str:
    """The working seats, each with its last step and how long ago, opening to its last steps.

    It is not part of the fragment the stream replaces on each read of Beads: it is made again every second
    from the sessions' output files, and sent as its own event only when its text changed, which is about
    once a minute for a still session because `factory_activity.ago` has minutes for its smallest unit.
    """
    if data is None or data.sessions_folder is None:
        return ""
    working: list[dict[str, object]] = []
    sessions: dict[str, str] = {}
    for one_seat in data.seats:
        if one_seat.get("state") == factory_runner.WORKING:
            working.append(one_seat)
            sessions[str(one_seat["seat"])] = str(one_seat.get("session") or "")
    if not working:
        return ""
    activities = factory_activity.read_activities(data.sessions_folder, sessions)
    page = "<h2>Working seats</h2>"
    for one_seat in working:
        key = str(one_seat["seat"])
        activity = activities.get(key, factory_activity.Activity())
        try:
            started = float(calendar.timegm(time.strptime(str(one_seat["started_at"]), "%Y-%m-%dT%H:%M:%SZ")))
        except ValueError:
            started = None
        quiet = factory_activity.is_quiet(activity, started, now)
        taken = factory_runner.issues_in_words(one_seat["issues"])  # type: ignore[arg-type]
        last = factory_activity.last_step_in_words(activity, now)
        flag = ' <span class="quiet">QUIET</span>' if quiet else ""
        steps = "".join(f"<li>{html.escape(step.summary)}</li>" for step in reversed(activity.steps))
        page += (
            f"<details><summary><strong>{html.escape(key)}</strong>{flag} on {html.escape(taken)}: "
            f"{html.escape(last)}</summary><ol>{steps or '<li>No output yet.</li>'}</ol></details>"
        )
    return page


def read_page_data(signature: Callable[[], object] | None = None) -> PageData:
    """Read what the page shows. Beads is read once, in one snapshot (goodall-g6t.1).

    The server passes the factory's `signature` (`factory_changes`), and the snapshot then comes through
    the file every view shares (`factory_shared_snapshot`, goodall-055d). With none it is read here and now.

    Raises a problem when Beads cannot be read. What waits on the owner also asks GitHub; when that
    cannot be gathered the history is still worth showing, without it.
    """
    snapshot: factory_snapshot.Snapshot | None = None
    if signature is not None:
        # Outside a repository there is no factory folder to share through, and the page still works.
        try:
            snapshot = factory_shared_snapshot.take(factory_runner.factory_folder(), signature).snapshot
        except factory_runner.RunnerProblem:
            snapshot = None
    if snapshot is None:
        snapshot = factory_snapshot.take()
    waiting: list[factory_owner.WaitingItem] | None
    try:
        waiting = factory_owner.gather_and_save(snapshot).items
    except (seat.SeatProblem, factory_runner.RunnerProblem):
        waiting = None
    # Outside a repository the page still works, without what the sessions did last.
    sessions_folder: Path | None = None
    seats: list[dict[str, object]] = []
    try:
        sessions_folder = factory_runner.factory_folder() / "sessions"
        seats = factory_runner.status(snapshot)["seats"]  # type: ignore[assignment]
    except factory_runner.RunnerProblem:
        pass
    return PageData(
        entries=snapshot.log_entries,
        details=issue_details_for(snapshot.log_entries, snapshot.issues),
        ready=snapshot.ready,
        triage_labels=factory_backlog.current_triage_labels(),
        waiting=waiting,
        seats=seats,
        sessions_folder=sessions_folder,
    )


def page_from_data(data: PageData, switch: str, age: str = "", script: str = "") -> str:
    return page_in_html(
        data.entries,
        data.details,
        data.ready,
        data.triage_labels,
        switch,
        data.waiting,
        age,
        script,
        activity_in_html(data, time.time()),
    )


def fragment_from_data(data: PageData, switch: str) -> str:
    return fragment_in_html(data.entries, data.details, data.ready, data.triage_labels, switch, data.waiting)


def make_current_page(notice: tuple[str, bool] | None = None) -> str:
    """The history page as the log and the factory are now, read while the caller waits.

    `notice` is what a start or stop just did. The server answers from its last read instead
    (`page_from_latest`); this is for a caller that wants the page as it is this moment.
    """
    switch = current_switch(notice)
    try:
        data = read_page_data()
    except seat.SeatProblem as problem:
        # The switch still shows, so the owner can see what a start or stop did while Beads is failing.
        return page_in_html(
            [],
            {},
            switch=switch + f'<p class="notice refused">The log could not be read. {html.escape(str(problem))}</p>',
            waiting=None,
        )
    return page_from_data(data, switch)


def seconds_in_words(seconds: float) -> str:
    whole_seconds = max(0, int(seconds))
    if whole_seconds < 120:
        return f"{whole_seconds} seconds"
    return duration_in_words(whole_seconds)


def failure_notice(latest: factory_refresher.Latest[PageData]) -> str:
    if not latest.failure:
        return ""
    return (
        '<p class="notice refused">The last read of Beads failed. '
        f"{html.escape(latest.failure)} It is tried again within a few seconds.</p>"
    )


# Data older than this is shown as stale: a quiet factory and a stuck view must look different.
STALE_AFTER_SECONDS = 15


# What opens the stream and applies what it sends. Three things it must not do: reset the scroll position,
# close a section the owner opened, or replace a form the owner has begun to fill in (the update waits until
# the form is sent or the field is put back). It also keeps the age line's clock ticking between reads.
LIVE_SCRIPT = """<script>
(function () {
  var STALE_AFTER_SECONDS = __STALE_AFTER_SECONDS__;
  var live = document.getElementById("live");
  var age = document.getElementById("age");
  if (!live || !window.EventSource) { return; }
  var shown = live.innerHTML;
  var waiting = null;
  var loadedRuns = {};
  var readAt = age ? Number(age.dataset.readAt) : 0;
  function edited(field) {
    if (field.tagName === "SELECT") {
      for (var option of field.options) { if (option.selected !== option.defaultSelected) { return true; } }
      return false;
    }
    if (field.type === "checkbox" || field.type === "radio") { return field.checked !== field.defaultChecked; }
    if (field.type === "submit" || field.type === "button" || field.type === "hidden") { return false; }
    return field.value !== field.defaultValue;
  }
  function beingFilledIn() {
    var fields = live.querySelectorAll("input, textarea, select");
    for (var field of fields) { if (edited(field)) { return true; } }
    return false;
  }
  function apply(html) {
    if (html === shown) { waiting = null; return; }
    if (beingFilledIn()) { waiting = html; return; }
    var open = [];
    live.querySelectorAll("details").forEach(function (one, index) { if (one.open) { open.push(index); } });
    var scrolled = [window.scrollX, window.scrollY];
    live.innerHTML = html;
    live.querySelectorAll("details").forEach(function (one, index) { one.open = open.indexOf(index) >= 0; });
    live.querySelectorAll("details.older-run").forEach(function (one) {
      var loaded = loadedRuns[one.dataset.startedAt];
      if (loaded !== undefined) { one.querySelector(".run-body").innerHTML = loaded; }
    });
    window.scrollTo(scrolled[0], scrolled[1]);
    shown = html;
    waiting = null;
  }
  function words(seconds) {
    seconds = Math.max(0, Math.floor(seconds));
    return seconds < 120 ? seconds + " seconds" : Math.floor(seconds / 60) + " minutes";
  }
  function pad(number) { return (number < 10 ? "0" : "") + number; }
  function local(seconds) {
    var date = new Date(seconds * 1000);
    var text = pad(date.getHours()) + ":" + pad(date.getMinutes()) + ":" + pad(date.getSeconds());
    return date.toDateString() === new Date().toDateString() ? text : date.toLocaleDateString() + " " + text;
  }
  function tick() {
    if (age && readAt) {
      var seconds = Date.now() / 1000 - readAt;
      age.className = seconds > STALE_AFTER_SECONDS ? "age stale" : "age";
      age.innerHTML = "Read from Beads at " + local(readAt) + ", " + words(seconds)
        + ' ago. <a href="/">Look again</a>.';
    }
  }
  var connection = document.getElementById("connection");
  function connected(isUp) {
    if (!connection) { return; }
    connection.className = isUp ? "connection" : "connection down";
    connection.textContent = isUp
      ? "Connected: this page updates as the factory changes."
      : "Reconnecting to the factory\u2026 what is shown may be out of date.";
  }
  var source = new EventSource("/events");
  source.onopen = function () { connected(true); };
  source.onerror = function () { connected(false); };
  source.addEventListener("page", function (message) {
    var page = JSON.parse(message.data);
    readAt = page.read_at;
    tick();
    apply(page.html);
  });
  var activity = document.getElementById("activity");
  source.addEventListener("activity", function (message) {
    if (!activity) { return; }
    var open = [];
    activity.querySelectorAll("details").forEach(function (one, index) { if (one.open) { open.push(index); } });
    activity.innerHTML = JSON.parse(message.data).html;
    activity.querySelectorAll("details").forEach(function (one, index) { one.open = open.indexOf(index) >= 0; });
  });
  // An older run is fetched when first opened, and kept so that a swap of the page does not lose it.
  live.addEventListener("toggle", function (message) {
    var one = message.target;
    if (!one.classList || !one.classList.contains("older-run") || !one.open) { return; }
    var key = one.dataset.startedAt;
    if (loadedRuns[key] !== undefined) { return; }
    fetch("/run?started_at=" + encodeURIComponent(key))
      .then(function (response) { return response.text(); })
      .then(function (body) { loadedRuns[key] = body; one.querySelector(".run-body").innerHTML = body; })
      .catch(function () {
        one.querySelector(".run-body").textContent = "The run could not be loaded. Close and open it again.";
      });
  }, true);
  live.addEventListener("input", function () { if (waiting !== null && !beingFilledIn()) { apply(waiting); } });
  live.addEventListener("submit", function () { source.close(); });
  setInterval(tick, 1000);
})();
</script>""".replace("__STALE_AFTER_SECONDS__", str(STALE_AFTER_SECONDS))


def age_in_html(read_at: float, now: float) -> str:
    """The line that says when the data was read, in the viewer's local time, and how long ago.

    The server writes it in its own local time, which is the owner's (the server runs on their Mac). The
    page's script rewrites it every second from `data-read-at`, using the browser's clock and zone.
    """
    stale = " stale" if now - read_at > STALE_AFTER_SECONDS else ""
    when = time.strftime("%H:%M:%S", time.localtime(read_at))
    return (
        f'<p class="age{stale}" id="age" data-read-at="{read_at}">'
        f'Read from Beads at {when}, {seconds_in_words(now - read_at)} ago. <a href="/">Look again</a>.</p>'
        '<p class="connection" id="connection">Reconnecting to the factory&hellip;</p>'
    )


def page_from_latest(latest: factory_refresher.Latest[PageData], switch: str, now: float) -> str:
    """The page from the server's last read of Beads, saying how old it is (goodall-g6t.2).

    Before the first read ends, the page is its frame: the switch, which costs nothing to learn, and a
    line saying Beads is being read, and it reloads itself. After it, the page opens the event stream and
    is changed by it (goodall-g6t.3). When the last read failed, the last good page stays, under a line
    that says so.
    """
    if latest.value is None or latest.read_at is None:
        status = f'<p class="reading">{READING_BEADS}</p><p><a href="/marks">Mark the router\'s decisions</a>.</p>'
        if latest.failure:
            status = (
                '<p class="notice refused">The last read of Beads failed. '
                f"{html.escape(latest.failure)} It is tried again on the next reload.</p>" + status
            )
        return head_in_html(reload_itself=True) + "<h1>Factory history</h1>" + switch + status + "</body></html>"
    return page_from_data(latest.value, switch + failure_notice(latest), age_in_html(latest.read_at, now), LIVE_SCRIPT)


def page_from_the_last_read(refresher: factory_refresher.Refresher[PageData], notice: tuple[str, bool] | None) -> str:
    """Answer from the last read. The change watcher decides when the next read is due, not the request."""
    return page_from_latest(refresher.latest(), current_switch(notice), time.time())


def events_from(refresher: factory_refresher.Refresher[PageData]) -> Iterator[str]:
    """The server-sent events for one open page: the current page at once, then each read's page.

    Why the current page at once: a browser that reconnects after the laptop slept, or after `view` was
    stopped and started, cannot know what it missed, so it is sent the whole page rather than a
    replay (list, then watch). Its `Last-Event-ID` is therefore not read. The id of an event is the
    number of reads finished, for the browser's own bookkeeping.

    A comment line every `SECONDS_BETWEEN_KEEP_ALIVE_LINES` keeps the connection from being closed as
    idle, and makes a closed tab show up as a failed write.
    """
    yield "retry: 2000\n\n"
    seen = -1
    activity_shown: str | None = None
    quiet_waits = 0.0
    while True:
        latest = refresher.latest()
        # What the working sessions did last is read from their files every second, not from Beads, and sent
        # only when its text changed (goodall-g6t.5).
        activity = activity_in_html(latest.value, time.time())
        if activity != activity_shown:
            activity_shown = activity
            yield f"event: activity\ndata: {json.dumps({'html': activity})}\n\n"
            quiet_waits = 0.0
        if latest.reads_finished != seen and latest.value is not None and latest.read_at is not None:
            seen = latest.reads_finished
            payload = json.dumps(
                {
                    "html": fragment_from_data(latest.value, current_switch(None) + failure_notice(latest)),
                    "read_at": latest.read_at,
                }
            )
            yield f"id: {seen}\nevent: page\ndata: {payload}\n\n"
            continue
        if not refresher.wait_for_a_read_after(max(seen, latest.reads_finished), SECONDS_BETWEEN_ACTIVITY_READS):
            quiet_waits += SECONDS_BETWEEN_ACTIVITY_READS
            if quiet_waits >= SECONDS_BETWEEN_KEEP_ALIVE_LINES:
                quiet_waits = 0.0
                yield ": keep-alive\n\n"


def make_factory_server(port: int) -> ThreadingHTTPServer:
    """The server `view` runs: the history page, and the page where the owner marks routing decisions.

    It starts reading Beads as it starts, not on the first request, so the page is filled in by the
    time the owner opens it (goodall-g6t.2). One `ChangeWatcher` decides when to read again, for every
    page open against this server (goodall-g6t.3).
    """
    signature = factory_changes.signature_of_the_factory()
    refresher = factory_refresher.Refresher(
        functools.partial(read_page_data, signature), (seat.SeatProblem, factory_runner.RunnerProblem)
    )
    changes = factory_changes.ChangeWatcher(refresher, signature)
    changes.start()

    def history_page(query: dict[str, str]) -> str:
        return page_from_the_last_read(refresher, None)

    def switch_and_show(fields: dict[str, str]) -> str:
        return page_from_the_last_read(refresher, start_or_stop(fields))

    def run_page(query: dict[str, str]) -> str:
        """One run's whole body, for a folded run being opened. From the last read, like every request."""
        data = refresher.latest().value
        if data is None:
            return "<p>Beads has not been read yet. Open the run again in a moment.</p>"
        return older_run_by_address(data.entries, data.details, query.get("started_at", ""))

    pages: dict[str, Page] = {"/": history_page, "/run": run_page, "/marks": factory_marking.current_page}
    forms: dict[str, Form] = {"/": switch_and_show, "/marks": factory_marking.save_and_show}
    streams: dict[str, Stream] = {"/events": lambda: events_from(refresher)}
    server = make_server(port, pages, forms, streams)
    close_the_socket = server.server_close

    def close_and_stop_watching() -> None:
        """Closing the server also ends the watcher: left running, its heartbeat keeps starting `bd` in
        whatever environment the process has by then, which in a test run was another test's home
        folder (goodall-1z00)."""
        changes.stop()
        close_the_socket()

    server.server_close = close_and_stop_watching  # type: ignore[method-assign]
    return server


def serve(port: int) -> str:
    """Serve the page until the owner stops this with Ctrl-C."""
    try:
        server = make_factory_server(port)
    except OSError as problem:
        print(
            f"Could not serve the history page at http://127.0.0.1:{port}/ ({problem.strerror}). "
            f"If it is already being served, open that address; otherwise pass --port 0 for any free port.",
            file=sys.stderr,
        )
        raise SystemExit(1) from problem
    address = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"The factory's history is at {address} . Press Ctrl-C to stop serving it.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return "Stopped serving the history page."

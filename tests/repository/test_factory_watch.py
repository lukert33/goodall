"""Tests for the factory's live terminal view: `python3 tools/factory.py watch` (goodall-k6q).

The owner tunes the factory by watching it, so the view answers four
questions: which seats are idle, what has failed in this run, what the
router has not yet routed, and what waits on the owner and with which
command. It shows and takes no commands.

These are outside-in tests: each one runs the command as a separate process,
against stand-ins for Beads and tmux (see `factory_workspace.py`). `--redraws 1`
draws once and exits, so a test needs no terminal.
"""

from __future__ import annotations

import json
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest
from factory_workspace import FACTORY_COMMAND, FactoryWorkspace

sys.path.insert(0, str(FACTORY_COMMAND.parent))
import factory_owner  # noqa: E402
import factory_refresher  # noqa: E402
import factory_watch  # noqa: E402


@pytest.fixture
def workspace(tmp_path: Path) -> FactoryWorkspace:
    workspace = FactoryWorkspace(tmp_path)
    workspace.install_tmux()
    # What waits on the owner includes pull requests, so the view reads GitHub: never the real one.
    workspace.install_gh()
    workspace.make_repository()
    return workspace


# Starting Python and importing the factory's modules, which the owner's 0.5 seconds does not count:
# a loaded test machine can take this long before the program's first line runs.
PYTHON_STARTUP_ALLOWANCE_SECONDS = 0.5

# How long `watch` may take to stop after Ctrl-C. It must stay well under the 10 seconds the slow
# bd sleeps for: that is the wait the test proves `watch` does not sit through. The bound is
# loose on purpose, because under load it measures interpreter shutdown, not goodall's code.
SECONDS_WATCH_MAY_TAKE_TO_STOP = 4

# How long the test waits before it gives up and reports a watch that never stopped. It is under the
# 10 seconds the slow bd sleeps for, so a watch that sat through the read cannot pass.
SECONDS_TO_WAIT_FOR_WATCH_TO_STOP = 8


def hours_ago(hours: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - hours * 60 * 60))


def watch_once(workspace: FactoryWorkspace) -> str:
    result = workspace.factory("watch", "--redraws", "1")
    assert result.returncode == 0, result.stderr
    return result.stdout


def queue_an_issue(workspace: FactoryWorkspace, issue_id: str, seat_key: str, **fields: object) -> None:
    workspace.add_issue(issue_id, assignee=seat_key, labels=["ready-for-agent"], **fields)


def row_of(screen: str, seat_key: str) -> str:
    return next(line for line in screen.splitlines() if line.startswith(seat_key))


def test_a_free_seat_with_an_empty_queue_is_said_to_be_idle(workspace: FactoryWorkspace) -> None:
    queue_an_issue(workspace, "goodall-aaa", "capture")

    screen = watch_once(workspace)

    assert "idle" in row_of(screen, "analysis")
    assert "free" in row_of(screen, "capture")
    assert "idle" not in row_of(screen, "capture")


def test_the_queue_length_is_a_column_and_the_counters_add_it_up(workspace: FactoryWorkspace) -> None:
    queue_an_issue(workspace, "goodall-aaa", "capture", title="Second to take", priority=2)
    queue_an_issue(workspace, "goodall-bbb", "capture", title="First to take", priority=1)

    screen = watch_once(workspace)

    assert row_of(screen, "capture").split()[2] == "2"
    assert "2 queued" in screen


def test_a_working_seat_shows_its_issue_how_long_and_which_attempt(workspace: FactoryWorkspace) -> None:
    queue_an_issue(workspace, "goodall-aaa", "capture", title="Record the thing")
    workspace.factory("start")
    workspace.factory("tick")
    workspace.factory(
        "take",
        "goodall-aaa",
        "--seat",
        "capture",
        "--session",
        workspace.metadata("goodall-seat-capture")["factory_session"],
    )
    workspace.set_metadata("goodall-seat-capture", factory_started_at=hours_ago(2))

    screen = watch_once(workspace)

    columns = row_of(screen, "capture").split()
    assert columns[:5] == ["capture", "quiet", "goodall-aaa", "2h00m", "1"]  # no output in two hours
    assert "1 working" in screen


def test_a_seat_held_by_a_session_the_factory_did_not_start_says_so(workspace: FactoryWorkspace) -> None:
    workspace.hold_seat("analysis", "the-owners-own-session")

    screen = watch_once(workspace)

    line = row_of(screen, "analysis")
    assert "held" in line
    assert "by the owner" in line
    assert "1 held" in screen


def test_ready_issues_not_yet_routed_are_counted(workspace: FactoryWorkspace) -> None:
    workspace.add_issue("goodall-xxx", labels=[])
    workspace.add_issue("goodall-yyy", labels=[])

    screen = watch_once(workspace)

    assert "2 unrouted" in screen


def test_one_line_counts_the_ready_issues_those_in_a_queue_and_those_waiting_on_the_owner(
    workspace: FactoryWorkspace,
) -> None:
    queue_an_issue(workspace, "goodall-aaa", "capture")
    workspace.add_issue("goodall-bbb", assignee="capture", labels=["needs-human-hands"])
    workspace.add_issue("goodall-ccc", labels=[])

    screen = watch_once(workspace)

    assert "3 ready issues: 1 in a queue, 1 waiting on you." in screen


def test_failures_in_this_run_are_listed_and_earlier_runs_are_not(workspace: FactoryWorkspace) -> None:
    workspace.start_a_run("2026-12-07T08:00:00Z")
    workspace.add_log_entry(
        kind="event", event="issue_settled", run="2026-12-07T08:00:00Z", at="2026-12-07T09:00:00Z",
        seat="capture", issue_id="goodall-aaa", attempt=1, outcome="failed", reason="it ended with no pull request",
    )  # fmt: skip
    workspace.add_log_entry(
        kind="event", event="session_stopped", run="2026-12-07T08:00:00Z", at="2026-12-07T09:30:00Z",
        seat="analysis",
    )  # fmt: skip
    workspace.add_log_entry(
        kind="event", event="issue_settled", run="2026-12-06T08:00:00Z", at="2026-12-06T09:00:00Z",
        seat="setup-and-surfaces", issue_id="goodall-old", attempt=1, outcome="failed", reason="old",
    )  # fmt: skip

    screen = watch_once(workspace)

    assert "goodall-aaa" in screen
    assert "attempt 1 failed" in screen
    assert "analysis: stopped at the limit" in screen
    assert "goodall-old" not in screen


def test_a_session_running_close_to_the_limit_is_flagged(workspace: FactoryWorkspace) -> None:
    queue_an_issue(workspace, "goodall-aaa", "capture")
    workspace.factory("start")
    workspace.factory("tick")
    workspace.set_metadata("goodall-seat-capture", factory_started_at=hours_ago(5.5))

    screen = watch_once(workspace)

    assert "capture: running close to the limit" in screen
    assert "limit" in row_of(screen, "capture")
    assert screen.index("capture ") < screen.index("analysis ")


def test_what_waits_on_the_owner_comes_with_the_command_to_type(workspace: FactoryWorkspace) -> None:
    workspace.add_issue("goodall-ppp", title="A stuck issue", labels=["parked", "ready-for-human"])
    workspace.add_seat_comment(
        "analysis", "[seat] no-handoff session=s1 at=2020-01-01T00:00:00Z how=ended\nEnded without a note."
    )

    screen = watch_once(workspace)

    assert "Waiting on you" in screen
    assert 'goodall-ppp ("A stuck issue") is parked' in screen
    assert "bd show goodall-ppp" in screen
    assert "The analysis seat is skipped until you look" in screen
    assert "python3 tools/factory.py looked analysis" in screen


def test_a_due_calibration_waits_on_the_owner(workspace: FactoryWorkspace) -> None:
    for number in range(1, 21):
        workspace.add_log_entry(
            kind="triage", issue_id=f"goodall-{number}", seat="capture", label="ready-for-agent",
            label_applied=True, confidence=0.5, reason="r", decided_at="2026-12-04T10:00:00Z",
        )  # fmt: skip

    screen = watch_once(workspace)

    assert "A calibration is due: python3 tools/factory.py calibrate" in screen


def test_nothing_waiting_on_the_owner_is_said_plainly(workspace: FactoryWorkspace) -> None:
    screen = watch_once(workspace)

    assert "Waiting on you: nothing" in screen


def test_a_redraw_that_fails_says_so_and_the_view_goes_on(workspace: FactoryWorkspace) -> None:
    workspace.make_bd_fail()

    result = workspace.factory("watch", "--redraws", "2", "--seconds-between-redraws", "1")

    assert result.returncode == 0, result.stderr
    assert result.stdout.count("The last read failed") == 2
    assert "Trying again" in result.stdout


URL = "https://github.com/example/goodall/pull/"


def a_pull_request_the_seats_sent_to_the_owner(workspace: FactoryWorkspace, number: int) -> None:
    workspace.add_pull_request(number, files=["src/goodall/capture/hook.py"])
    workspace.add_log_entry(
        kind="merge_outcome", pull_request=f"{URL}{number}", issue_id="goodall-rrr", outcome="to_owner",
        reasons=["It changes what goodall copies."], decided_at="2026-12-07T10:00:00Z",
    )  # fmt: skip


def waiting_items(workspace: FactoryWorkspace) -> list[dict[str, str]]:
    result = workspace.factory("waiting", "--json")
    assert result.returncode == 0, result.stderr
    found: list[dict[str, str]] = json.loads(result.stdout)["waiting"]
    return found


def owner_list_file(workspace: FactoryWorkspace) -> Path:
    return workspace.working_directory / ".git" / "goodall-factory" / "owner-waiting.json"


def test_watch_lists_the_loudest_of_the_items_waiting_shows_and_counts_the_rest(workspace: FactoryWorkspace) -> None:
    workspace.add_issue("goodall-ppp", title="A stuck issue", labels=["parked"])
    workspace.add_issue("goodall-qqq", title="A question", labels=["needs-human-input"])
    workspace.add_seat_comment(
        "analysis", "[seat] no-handoff session=s1 at=2020-01-01T00:00:00Z how=ended\nEnded without a note."
    )
    a_pull_request_the_seats_sent_to_the_owner(workspace, 7)

    screen = watch_once(workspace)
    items = waiting_items(workspace)

    assert len(items) == 4
    for item in items[:3]:
        assert item["what"] in screen
        assert item["next_step"] in screen
    assert items[3]["what"] not in screen
    assert "+1 more: python3 tools/factory.py waiting" in screen


def test_watch_shows_the_list_a_pass_gathered_in_the_last_minute_without_asking_github_again(
    workspace: FactoryWorkspace,
) -> None:
    a_pull_request_the_seats_sent_to_the_owner(workspace, 7)
    workspace.factory("tick")
    # GitHub no longer lists it, but the list gathered a moment ago still does.
    workspace.gh_state_file.write_text(json.dumps({"pull_requests": {}, "comments": {}}))

    screen = watch_once(workspace)

    assert f"{URL}7 waits for you" in screen


def test_watch_gathers_the_list_again_once_it_is_over_a_minute_old(workspace: FactoryWorkspace) -> None:
    owner_list_file(workspace).parent.mkdir(parents=True, exist_ok=True)
    owner_list_file(workspace).write_text(
        json.dumps(
            {
                "version": 1,
                "gathered_at": "2020-01-01T00:00:00Z",
                "items": [{"key": "old", "kind": "asks", "what": "An item that went away.", "next_step": "nothing"}],
                "warnings": [],
            }
        )
    )
    a_pull_request_the_seats_sent_to_the_owner(workspace, 7)

    screen = watch_once(workspace)

    assert "An item that went away." not in screen
    assert f"{URL}7 waits for you" in screen


def test_watch_says_when_github_could_not_be_read(workspace: FactoryWorkspace) -> None:
    (workspace.fake_bin / "gh").unlink()
    workspace.extra_environment["PATH"] = str(workspace.fake_bin) + ":/usr/bin:/bin"

    screen = watch_once(workspace)

    assert "GitHub could not be read" in screen


# --- Drawn at once, filled in when the read ends (goodall-g6t.2) ----------------------------------


def start_watching(workspace: FactoryWorkspace) -> subprocess.Popen[str]:
    """Start `watch` as the owner does, in a process of its own that goes on until it is stopped.

    The child gets the default SIGINT action back first. A pytest run started in the background (a script, a
    CI step, another agent's shell) has SIGINT ignored, the child inherits that, and Python then installs no
    Ctrl-C handler at all: watch never sees the signal and the test hangs (goodall-cgm2). The owner's terminal
    never ignores it.
    """
    return subprocess.Popen(
        [sys.executable, str(FACTORY_COMMAND), "watch"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        cwd=workspace.working_directory,
        env=workspace.environment(),
        preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL),
    )


def test_watch_draws_its_first_frame_at_once_while_beads_is_slow(workspace: FactoryWorkspace) -> None:
    workspace.make_bd_slow(10)
    started = time.monotonic()
    process = start_watching(workspace)
    try:
        assert process.stdout is not None
        first_line = process.stdout.readline()
        waited = time.monotonic() - started
    finally:
        process.kill()
        process.wait(timeout=10)

    assert "The factory is not running" in first_line
    assert waited < 0.5 + PYTHON_STARTUP_ALLOWANCE_SECONDS


def test_ctrl_c_stops_watch_when_the_test_run_itself_ignores_ctrl_c(workspace: FactoryWorkspace) -> None:
    """A pytest run in the background has SIGINT ignored; watch's process must still answer Ctrl-C."""
    before = signal.signal(signal.SIGINT, signal.SIG_IGN)
    try:
        test_ctrl_c_stops_watch_without_waiting_for_a_slow_read(workspace)
    finally:
        signal.signal(signal.SIGINT, before)


def test_ctrl_c_stops_watch_without_waiting_for_a_slow_read(workspace: FactoryWorkspace) -> None:
    workspace.make_bd_slow(10)
    process = start_watching(workspace)
    assert process.stdout is not None
    assert process.stderr is not None
    process.stdout.readline()

    process.send_signal(signal.SIGINT)
    stopped = time.monotonic()
    try:
        exit_code = process.wait(timeout=SECONDS_TO_WAIT_FOR_WATCH_TO_STOP)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()
        stderr = process.stderr.read()
        raise AssertionError(
            f"watch was still running {SECONDS_TO_WAIT_FOR_WATCH_TO_STOP} s after Ctrl-C. stderr: {stderr!r}"
        ) from None
    waited = time.monotonic() - stopped
    stderr = process.stderr.read()

    assert exit_code == 0, f"watch exited with {exit_code} after {waited:.2f} s. stderr: {stderr!r}"
    assert waited < SECONDS_WATCH_MAY_TAKE_TO_STOP, f"watch took {waited:.2f} s to stop. stderr: {stderr!r}"


def test_the_first_frame_says_beads_is_being_read_and_the_screen_fills_in_after(
    workspace: FactoryWorkspace,
) -> None:
    queue_an_issue(workspace, "goodall-aaa", "capture", title="Record the thing")

    screen = watch_once(workspace)

    assert screen.index("Reading Beads") < screen.index("capture ")


def test_a_failed_read_keeps_the_last_good_screen_under_a_line_that_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(factory_watch, "draw", lambda view, color=False: f"Seats: {view['seats']}\n")
    latest = factory_refresher.Latest[dict[str, object]](
        value={"seats": "as read before"}, read_at=100.0, failure="Beads could not answer.", failed_at=130.0
    )

    screen = factory_watch.screen_for(latest, first_frame="the frame\n", seconds_between_redraws=5)

    assert screen.index("The last read failed") < screen.index("Seats: as read before")
    assert "Beads could not answer." in screen
    assert "Trying again in 5 seconds." in screen
    assert "the frame" not in screen


def test_the_screen_starts_with_when_it_was_read_and_how_long_ago(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(factory_watch, "draw", lambda view, color=False: "Seats: fine\n")
    latest = factory_refresher.Latest[dict[str, object]](value={}, read_at=1000.0)

    screen = factory_watch.screen_for(latest, first_frame="the frame\n", seconds_between_redraws=5, now=1003.0)

    first_line = screen.splitlines()[0]
    assert first_line == f"As of {factory_watch.clock(1000.0)}, 3 s ago"
    assert "Seats: fine" in screen


def test_the_age_line_changes_look_once_the_data_is_older_than_the_threshold(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(factory_watch, "draw", lambda view, color=False: "Seats: last snapshot\n")
    latest = factory_refresher.Latest[dict[str, object]](value={}, read_at=1000.0)

    fresh = factory_watch.screen_for(latest, first_frame="f\n", seconds_between_redraws=5, now=1010.0)
    stale = factory_watch.screen_for(latest, first_frame="f\n", seconds_between_redraws=5, now=1040.0)

    assert "STALE" not in fresh.splitlines()[0]
    assert "40 s ago" in stale.splitlines()[0]
    assert "STALE" in stale.splitlines()[0]
    assert "Seats: last snapshot" in stale


def a_view_with_waiting(items: list[factory_owner.WaitingItem]) -> dict[str, object]:
    return {"waiting": factory_owner.WaitingList(items, [], True), "calibration_due": False}


def test_the_watch_shows_the_three_loudest_items_then_a_count_of_the_rest() -> None:
    items = [
        factory_owner.WaitingItem("c", "cited_draft", "Draft cited.", "bd show c"),
        factory_owner.WaitingItem("p", "pull_request", "Pull request open.", "gh pr view 1"),
        factory_owner.WaitingItem("k", "parked", "Issue parked.", "bd show k"),
        factory_owner.WaitingItem("a", "asks", "Issue asks.", "bd show a"),
    ]

    lines = factory_watch.waits_on_the_owner(a_view_with_waiting(items))

    assert lines == [
        "Issue asks. Next: bd show a",
        "Issue parked. Next: bd show k",
        "Pull request open. Next: gh pr view 1",
        "+1 more: python3 tools/factory.py waiting",
    ]


def a_view_with_seats(seats: list[dict[str, object]]) -> dict[str, object]:
    return {
        "status": {"running": True, "run_started_at": "2026-12-09T10:00:00Z", "seats": seats},
        "unrouted": 3,
        "parked": 1,
        "ready": "5 ready issues: 2 in a queue, 1 waiting on you.",
        "failures": [],
        "waiting": factory_owner.WaitingList(items=[], warnings=[], github_was_read=True),
        "calibration_due": False,
    }


def a_seat(key: str, state: str, queue_length: int = 0, **fields: object) -> dict[str, object]:
    one_seat: dict[str, object] = {
        "seat": key,
        "state": state,
        "queue_length": queue_length,
        "queue": [],
        "issues": [],
        "started_at": "",
        "attempts": 0,
        "held_since": "",
        "handoff_asked": False,
    }
    one_seat.update(fields)
    return one_seat


def test_the_seat_table_fits_80_columns_and_puts_problem_seats_first() -> None:
    view = a_view_with_seats(
        [
            a_seat("analysis", "free"),
            a_seat("attribution-and-export", "free", 2),
            a_seat("capture", "held", held_since="2026-12-09T09:00:00Z"),
            a_seat("foundations", "skipped", 1),
            a_seat(
                "setup-and-surfaces",
                "working",
                started_at=hours_ago(1),
                attempts=2,
                issues=[{"issue_id": "goodall-very-long-id.12.3", "issue_title": "x"}],
            ),
        ]
    )

    screen = factory_watch.draw(view)

    for line in screen.splitlines():
        assert len(line) <= 80, line
    order = [line.split()[0] for line in screen.splitlines() if line.split() and line.split()[0] in SEAT_KEYS_SHOWN]
    assert order[0] == "foundations"
    assert order.index("setup-and-s\u2026") < order.index("capture") < order.index("attribution\u2026")
    assert order[-1] == "analysis"
    assert "1 working  1 idle  1 held  1 skipped" in screen
    assert "3 queued  3 unrouted  1 parked" in screen


SEAT_KEYS_SHOWN = {"analysis", "attribution\u2026", "capture", "foundations", "setup-and-s\u2026"}


def test_a_state_word_is_colored_only_when_asked_and_the_word_stays_either_way() -> None:
    view = a_view_with_seats([a_seat("foundations", "skipped")])

    plain = factory_watch.draw(view)
    colored = factory_watch.draw(view, color=True)

    assert "\x1b[" not in plain
    assert "\x1b[31mskipped" in colored
    assert "skipped" in plain


def test_color_is_off_when_not_a_terminal_and_when_no_color_is_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    assert factory_watch.use_color() is True
    monkeypatch.setenv("NO_COLOR", "1")
    assert factory_watch.use_color() is False
    monkeypatch.delenv("NO_COLOR")
    monkeypatch.setattr(sys.stdout, "isatty", lambda: False)
    assert factory_watch.use_color() is False

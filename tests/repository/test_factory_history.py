"""Tests for the factory's history page (goodall-355).

The page's content is made by a function over the log's entries, so most
tests call it directly. The server is tested on a free port on 127.0.0.1,
and `factory.py view` is driven as a separate process once, to show it
starts and prints its address.
"""

from __future__ import annotations

import http.client
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from factory_workspace import FACTORY_COMMAND, FactoryWorkspace

sys.path.insert(0, str(FACTORY_COMMAND.parent))
import factory_history  # noqa: E402
import factory_owner  # noqa: E402
import factory_refresher  # noqa: E402

RUN = "2026-12-07T09:00:00Z"


def event(name: str, at: str, **details: object) -> dict[str, object]:
    entry: dict[str, object] = {"version": 1, "kind": "event", "event": name, "run": RUN, "at": at}
    entry.update(details)
    return entry


def a_run() -> list[dict[str, object]]:
    return [
        event("run_started", RUN),
        event("session_started", "2026-12-07T09:10:00Z", seat="capture", session="s1"),
        event("issue_taken", "2026-12-07T09:11:00Z", seat="capture", issue_id="goodall-aaa", attempt=1),
        event(
            "issue_settled",
            "2026-12-07T09:50:00Z",
            seat="capture",
            issue_id="goodall-aaa",
            attempt=1,
            outcome="succeeded",
        ),
        event(
            "session_ended",
            "2026-12-07T10:10:00Z",
            seat="capture",
            session="s1",
            started_at="2026-12-07T09:10:00Z",
            left_a_handoff_note=True,
            was_stopped=False,
        ),
        event(
            "issue_settled",
            "2026-12-07T10:11:00Z",
            seat="analysis",
            issue_id="goodall-bbb",
            attempt=1,
            outcome="failed",
            reason="no pull request",
        ),
        event(
            "issue_parked", "2026-12-07T10:12:00Z", seat="analysis", issue_id="goodall-bbb", reason="no pull request"
        ),
        {
            "version": 1,
            "kind": "send_back",
            "run": RUN,
            "seat": "capture",
            "issue_id": "goodall-aaa",
            "feedback": ["review"],
            "decided_at": "2026-12-07T10:30:00Z",
        },
        event("run_stop_asked", "2026-12-07T11:00:00Z"),
        {"version": 1, "kind": "triage", "run": RUN, "issue_id": "goodall-zzz"},
    ]


def test_totals_count_what_the_owner_tunes_by() -> None:
    (run,) = factory_history.group_into_runs(a_run())

    assert run.totals.issues_done == 1
    assert run.totals.failed_attempts == 1
    assert run.totals.parked == 1
    assert run.totals.sent_back == 1
    assert run.totals.seconds_waited_to_start == 600
    assert run.totals.session_seconds == [3600]
    assert run.stopped_at == "2026-12-07T11:00:00Z"


def test_runs_are_listed_newest_first_and_events_stay_in_order() -> None:
    older = [event("run_started", "2026-12-01T09:00:00Z") | {"run": "2026-12-01T09:00:00Z"}]
    runs = factory_history.group_into_runs(older + a_run())

    assert [run.started_at for run in runs] == [RUN, "2026-12-01T09:00:00Z"]
    assert [entry.get("event") for entry in runs[0].entries][:3] == ["run_started", "session_started", "issue_taken"]


def test_the_page_names_issues_by_id_and_title_and_links_the_pull_request_safely() -> None:
    details = {
        "goodall-aaa": factory_history.IssueDetails(
            "Fix <b>the</b> thing", "https://github.com/lukert33/goodall/pull/1"
        ),
        "goodall-bbb": factory_history.IssueDetails("Other", "javascript:alert(1)"),
    }

    page = factory_history.page_in_html(a_run(), details, [], [])

    assert "goodall-aaa (Fix &lt;b&gt;the&lt;/b&gt; thing)" in page
    assert '<a href="https://github.com/lukert33/goodall/pull/1">pull request</a>' in page
    assert "javascript:" not in page
    assert "Issues done: 1" in page


def test_the_page_with_no_log_says_so() -> None:
    assert "has not logged any run" in factory_history.page_in_html([], {}, [], [])


@pytest.fixture
def server() -> object:
    running = factory_history.make_server(0, {"/": lambda query: "<p>the page</p>"}, {})
    thread = threading.Thread(target=running.serve_forever, daemon=True)
    thread.start()
    yield running
    running.shutdown()
    running.server_close()


def request(server: object, method: str, headers: dict[str, str] | None = None, path: str = "/") -> tuple[int, str]:
    port = server.server_address[1]  # type: ignore[attr-defined]
    connection = http.client.HTTPConnection("127.0.0.1", port)
    connection.request(method, path, headers=headers or {})
    response = connection.getresponse()
    body = response.read().decode()
    connection.close()
    return response.status, body


def test_the_server_listens_on_loopback_only_and_serves_the_page(server: object) -> None:
    assert server.server_address[0] == "127.0.0.1"  # type: ignore[attr-defined]
    assert request(server, "GET") == (200, "<p>the page</p>")


def test_the_server_refuses_a_request_for_another_host(server: object) -> None:
    status, _body = request(server, "GET", {"Host": "evil.example"})

    assert status == 403


def test_the_server_refuses_a_request_from_another_origin(server: object) -> None:
    status, _body = request(server, "GET", {"Origin": "http://evil.example"})

    assert status == 403


def test_the_server_refuses_a_post_that_does_not_say_where_it_came_from(server: object) -> None:
    """Every current browser sends Origin with a post, so a post without one is not trusted."""
    assert request(server, "POST")[0] == 403


def test_the_server_accepts_a_request_from_its_own_origin(server: object) -> None:
    port = server.server_address[1]  # type: ignore[attr-defined]

    status, _body = request(server, "GET", {"Origin": f"http://127.0.0.1:{port}"})

    assert status == 200


def test_the_history_page_is_read_only_and_other_paths_are_not_found(server: object) -> None:
    port = server.server_address[1]  # type: ignore[attr-defined]

    assert request(server, "POST", {"Origin": f"http://127.0.0.1:{port}"})[0] == 405
    assert request(server, "GET", path="/elsewhere")[0] == 404


def served_page(workspace: FactoryWorkspace) -> str:
    """Run `factory.py view` as the owner does, fetch the page once, and stop it."""
    process = subprocess.Popen(
        [sys.executable, str(FACTORY_COMMAND), "view", "--port", "0"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        cwd=workspace.base_directory,
        env=workspace.environment(),
    )
    try:
        assert process.stdout is not None
        first_line = process.stdout.readline()
        address = first_line.split("is at ")[1].split(" ")[0]
        port = int(address.rsplit(":", 1)[1].rstrip("/"))
        body = fetch(port)
        # The first answer may be the page's frame, drawn before the first read of Beads ends.
        deadline = time.monotonic() + 20
        while factory_history.READING_BEADS in body and time.monotonic() < deadline:
            time.sleep(0.1)
            body = fetch(port)
    finally:
        process.terminate()
        process.wait(timeout=10)
    return body


def fetch(port: int) -> str:
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    connection.request("GET", "/")
    body = connection.getresponse().read().decode()
    connection.close()
    return body


def start_serving(workspace: FactoryWorkspace) -> tuple[subprocess.Popen[str], int]:
    """Run `factory.py view` as the owner does, and return it with the port it serves on."""
    process = subprocess.Popen(
        [sys.executable, str(FACTORY_COMMAND), "view"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        cwd=workspace.base_directory,
        env=workspace.environment(),
    )
    assert process.stdout is not None
    first_line = process.stdout.readline()
    address = first_line.split("is at ")[1].split(" ")[0]
    return process, int(address.rsplit(":", 1)[1].rstrip("/"))


def test_view_prints_its_address_and_serves_the_log(tmp_path: Path) -> None:
    workspace = FactoryWorkspace(tmp_path)
    workspace.add_issue("goodall-aaa", title="Fix the thing")
    workspace.add_log_entry(kind="event", event="run_started", run=RUN, at=RUN)
    workspace.add_log_entry(
        kind="event", event="issue_taken", run=RUN, at=RUN, seat="capture", issue_id="goodall-aaa", attempt=1
    )

    body = served_page(workspace)

    assert "goodall-aaa (Fix the thing)" in body


def test_view_shows_why_the_queues_hold_what_they_hold(tmp_path: Path) -> None:
    workspace = FactoryWorkspace(tmp_path)
    workspace.add_issue("goodall-aaa", title="Queued <work>", assignee="capture", labels=["ready-for-agent"])
    workspace.add_issue("goodall-bbb", title="A decision", assignee="capture", labels=["needs-human-input"])
    workspace.add_issue("goodall-ccc", title="Not routed yet", labels=[])
    workspace.add_issue("goodall-ddd", title="Old label", assignee="analysis", labels=["ready-for-human"])
    workspace.add_log_entry(
        kind="triage", version=2, issue_id="goodall-ccc", seat="capture", label="needs-agent-triage",
        label_the_agent_chose="ready-for-agent", label_applied=True, confidence=0.6, reason="unsure",
        decided_at="2026-12-07T09:00:00Z",
    )  # fmt: skip
    workspace.add_log_entry(
        kind="mark", version=2, decision=1, mark="disagree", seat_judgment="right", label_judgment="wrong",
        right_label="ready-for-agent", marked_at="2026-12-07T10:00:00Z",
    )  # fmt: skip
    body = served_page(workspace)

    assert "Queued &lt;work&gt;" in body
    assert "4 ready issues" in body
    assert "<strong>1</strong> in a seat's queue" in body
    assert "<strong>1</strong> waiting on the owner" in body
    assert "ready-for-human" in body
    assert "under 0.8" in body
    assert "would have let 1 through" in body


def test_the_page_lists_what_waits_on_the_owner_first_and_safely() -> None:
    waiting = [
        factory_owner.WaitingItem("parked goodall-ppp", "parked", "goodall-ppp <b>is</b> parked", "bd show goodall-ppp")
    ]

    page = factory_history.page_in_html(a_run(), {}, waiting=waiting)

    assert page.index("Waiting on you") < page.index("Issues done")
    assert "goodall-ppp &lt;b&gt;is&lt;/b&gt; parked" in page
    assert "bd show goodall-ppp" in page


def test_the_list_of_what_waits_on_the_owner_has_an_address_of_its_own() -> None:
    page = factory_history.page_in_html(a_run(), {}, waiting=[])

    assert f'<h2 id="{factory_history.WAITING_ON_YOU_ANCHOR}">Waiting on you</h2>' in page


def test_view_serves_on_a_fixed_port_by_default(tmp_path: Path) -> None:
    workspace = FactoryWorkspace(tmp_path)

    result = workspace.factory("view", "--help")

    assert result.returncode == 0, result.stderr
    assert f"Default: {factory_history.DEFAULT_PORT}" in result.stdout


def test_view_says_where_the_page_already_is_when_its_port_is_taken(tmp_path: Path) -> None:
    workspace = FactoryWorkspace(tmp_path)
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        port = taken.getsockname()[1]

        result = workspace.factory("view", "--port", str(port))

    assert result.returncode == 1
    assert f"http://127.0.0.1:{port}/" in result.stderr
    assert "--port 0" in result.stderr
    assert "Traceback" not in result.stderr


def test_the_page_says_when_nothing_waits_on_the_owner() -> None:
    assert "Nothing waits on you." in factory_history.page_in_html(a_run(), {}, waiting=[])


def test_the_page_shows_a_decision_that_waits_for_the_owner() -> None:
    waiting = event(
        "waits_for_owner",
        "2026-12-07T10:40:00Z",
        seat="capture",
        issue_id="goodall-aaa",
        reason="Whether the export may copy window titles.",
    )

    page = factory_history.page_in_html(a_run() + [waiting], {})

    assert "waits for the owner to decide: Whether the export may copy window titles." in page


# --- Drawn at once, filled in behind (goodall-g6t.2) ------------------------------------------------


def test_the_page_is_answered_at_once_while_beads_is_slow(tmp_path: Path) -> None:
    workspace = FactoryWorkspace(tmp_path)
    workspace.install_tmux()
    workspace.add_issue("goodall-aaa", title="Fix the thing")
    workspace.make_bd_slow(10)
    process, port = start_serving(workspace)
    try:
        timings: list[float] = []
        bodies: list[str] = []
        for _request in range(2):
            started = time.monotonic()
            bodies.append(fetch(port))
            timings.append(time.monotonic() - started)
    finally:
        process.terminate()
        process.wait(timeout=10)

    assert timings[1] < 0.2
    assert factory_history.READING_BEADS in bodies[0]
    assert "The factory is off." in bodies[0]


def page_data(title: str) -> factory_history.PageData:
    entries = [event("run_started", RUN), event("issue_taken", RUN, seat="capture", issue_id="goodall-aaa", attempt=1)]
    details = {"goodall-aaa": factory_history.IssueDetails(title=title, pull_request_url="")}
    return factory_history.PageData(entries=entries, details=details, ready=[], triage_labels=[], waiting=[])


def test_a_page_from_the_last_read_says_how_old_it_is() -> None:
    latest = factory_refresher.Latest(value=page_data("Fix the thing"), read_at=100.0)

    page = factory_history.page_from_latest(latest, switch="", now=112.0)

    assert "goodall-aaa (Fix the thing)" in page
    assert "12 seconds ago" in page


def test_a_failed_read_keeps_the_last_good_page_and_says_the_read_failed() -> None:
    latest = factory_refresher.Latest(
        value=page_data("Fix the thing"), read_at=100.0, failure="Beads could not answer.", failed_at=130.0
    )

    page = factory_history.page_from_latest(latest, switch="", now=131.0)

    assert "goodall-aaa (Fix the thing)" in page
    assert "The last read of Beads failed" in page
    assert "Beads could not answer." in page


def test_before_the_first_read_ends_the_page_is_a_frame_that_reloads_itself() -> None:
    page = factory_history.page_from_latest(factory_refresher.Latest(), switch="<p>the switch</p>", now=1.0)

    assert factory_history.READING_BEADS in page
    assert "<p>the switch</p>" in page
    assert '<meta http-equiv="refresh" content="2;url=/">' in page
    assert "has not logged any run" not in page


def test_seconds_between_does_not_read_utc_times_as_local_across_a_daylight_saving_change(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TZ", "America/New_York")
    time.tzset()
    try:
        # Read as local New York times, 01:00 and 04:00 on 2026-03-08 are two hours apart, because the clocks
        # skipped 02:00 to 03:00 that night. Read as UTC, as they are, they are three hours apart.
        seconds = factory_history.seconds_between("2026-03-08T01:00:00Z", "2026-03-08T04:00:00Z")
    finally:
        monkeypatch.delenv("TZ")
        time.tzset()

    assert seconds == 10800


def test_the_age_line_gives_the_local_time_it_was_read_and_marks_old_data_stale() -> None:
    latest = factory_refresher.Latest(value=page_data("Fix the thing"), read_at=100.0)

    fresh = factory_history.page_from_latest(latest, switch="", now=105.0)
    stale = factory_history.page_from_latest(latest, switch="", now=140.0)

    assert 'class="age"' in fresh
    assert 'class="age stale"' in stale
    assert time.strftime("%H:%M:%S", time.localtime(100.0)) in fresh


def test_the_page_shows_whether_its_stream_is_connected() -> None:
    latest = factory_refresher.Latest(value=page_data("Fix the thing"), read_at=100.0)

    page = factory_history.page_from_latest(latest, switch="", now=105.0)

    assert 'id="connection"' in page
    assert "Reconnecting" in page
    assert "onerror" in page or '"error"' in page


def test_times_are_shown_in_local_time_with_the_date_only_when_it_is_not_today() -> None:
    today = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    assert factory_history.local_time_of(today) == time.strftime("%H:%M:%S", time.localtime())
    assert factory_history.local_time_of("2020-01-02T03:04:05Z").startswith("2020-01-0")
    assert factory_history.local_time_of("not a time") == "not a time"


def four_waiting_items() -> list[factory_owner.WaitingItem]:
    return [
        factory_owner.WaitingItem("c", "cited_draft", "Draft cited.", "bd show c"),
        factory_owner.WaitingItem("p", "pull_request", "Pull request open.", "gh pr view 1"),
        factory_owner.WaitingItem("k", "parked", "Issue parked.", "bd show k"),
        factory_owner.WaitingItem("a", "asks", "Issue asks.", "bd show a"),
    ]


def test_the_page_shows_the_three_loudest_waiting_items_and_folds_the_rest() -> None:
    page = factory_history.waiting_in_html(four_waiting_items())

    assert page.index("Issue asks.") < page.index("Issue parked.") < page.index("Pull request open.")
    assert page.index("<details><summary>1 more waiting on you</summary>") < page.index("Draft cited.")
    assert page.index("Pull request open.") < page.index("<details>")
    assert "bd show c" in page


def test_the_page_has_no_fold_when_three_or_fewer_items_wait() -> None:
    page = factory_history.waiting_in_html(four_waiting_items()[:3])

    assert "<details>" not in page


def test_the_page_says_nothing_waits_on_the_owner_when_nothing_does() -> None:
    assert "Nothing waits on you" in factory_history.waiting_in_html([])


def a_run_with_two_seats() -> list[dict[str, object]]:
    def ended(seat: str, at: str, started_at: str) -> dict[str, object]:
        return event(
            "session_ended",
            at,
            seat=seat,
            session="s",
            started_at=started_at,
            left_a_handoff_note=True,
            was_stopped=False,
        )

    return [
        event("run_started", RUN),
        event("session_started", "2026-12-07T09:00:00Z", seat="capture", session="s1"),
        event("session_started", "2026-12-07T09:10:00Z", seat="analysis", session="s2"),
        event("issue_settled", "2026-12-07T09:30:00Z", seat="capture", issue_id="a", attempt=1, outcome="succeeded"),
        ended("capture", "2026-12-07T09:40:00Z", "2026-12-07T09:00:00Z"),
        event("issue_settled", "2026-12-07T09:50:00Z", seat="analysis", issue_id="b", attempt=1, outcome="failed"),
        ended("analysis", "2026-12-07T10:00:00Z", "2026-12-07T09:10:00Z"),
        event("session_started", "2026-12-07T10:30:00Z", seat="capture", session="s3"),
    ]


def test_the_timeline_has_one_lane_per_seat_and_one_labeled_bar_per_session() -> None:
    (run,) = factory_history.group_into_runs(a_run_with_two_seats())

    svg = factory_history.timeline_in_html(run)

    assert svg.count('class="lane"') == 2
    assert svg.count('class="session"') == 3
    # Lanes in the order seats first appear; bars inside a lane in time order.
    assert svg.index("<title>capture: done") < svg.index("<title>capture: running")
    assert svg.index("<title>capture: running") < svg.index("<title>analysis: failed")
    assert "<title>capture: done" in svg
    assert "<title>analysis: failed" in svg
    assert "<title>capture: running" in svg


def test_the_timeline_never_relies_on_color_alone() -> None:
    (run,) = factory_history.group_into_runs(a_run_with_two_seats())

    svg = factory_history.timeline_in_html(run)

    assert "<pattern" in svg
    assert ">failed</text>" in svg
    assert ">done</text>" in svg


def test_a_run_with_no_sessions_has_no_timeline() -> None:
    (run,) = factory_history.group_into_runs([event("run_started", RUN)])

    assert factory_history.timeline_in_html(run) == ""


def test_the_events_under_the_timeline_are_newest_first_with_failures_marked() -> None:
    page = factory_history.page_in_html(a_run_with_two_seats(), {}, [], [])

    table = page[page.index("<th>When</th>") :]
    assert table.index("A session started for the capture seat") < table.index("attempt 1 failed")
    assert table.index("attempt 1 failed") < table.index("The run started")
    assert page.count('class="failure"') == 1


def many_runs(count: int, sessions_per_run: int = 4) -> list[dict[str, object]]:
    """A log of `count` runs, one a day, each with sessions, settled issues and a stop."""
    entries: list[dict[str, object]] = []
    for day in range(count):
        started = f"2026-11-{day % 28 + 1:02d}T{day // 28 + 1:02d}:00:00Z"
        entries.append(event("run_started", started) | {"run": started})
        for number in range(sessions_per_run):
            at = f"2026-11-{day % 28 + 1:02d}T{day // 28 + 1:02d}:{number + 1:02d}:00Z"
            later = f"2026-11-{day % 28 + 1:02d}T{day // 28 + 1:02d}:{number + 30:02d}:00Z"
            seat = f"seat{number}"
            entries.append(event("session_started", at, seat=seat, session="s") | {"run": started})
            entries.append(
                event(
                    "issue_settled",
                    later,
                    seat=seat,
                    issue_id=f"goodall-{day}-{number}",
                    attempt=1,
                    outcome="succeeded",
                )
                | {"run": started}
            )
            entries.append(
                event("session_ended", later, seat=seat, session="s", started_at=at, was_stopped=False)
                | {"run": started}
            )
        entries.append(
            event("run_stop_asked", f"2026-11-{day % 28 + 1:02d}T{day // 28 + 1:02d}:55:00Z") | {"run": started}
        )
    return entries


def test_only_the_newest_run_is_drawn_in_full_and_older_runs_are_folded_and_empty() -> None:
    fragment = factory_history.fragment_in_html(many_runs(3), {})

    assert fragment.count("<th>When</th>") == 1
    assert fragment.count('<details class="older-run"') == 2
    assert 'data-started-at="2026-11-01T01:00:00Z"' in fragment
    assert "goodall-0-0" not in fragment


def test_an_older_run_is_served_whole_from_its_own_address() -> None:
    entries = many_runs(3)

    section = factory_history.older_run_by_address(entries, {}, "2026-11-01T01:00:00Z")

    assert "goodall-0-0" in section
    assert "<th>When</th>" in section
    assert "goodall-2-0" not in section


def test_an_unknown_run_is_said_not_to_exist() -> None:
    assert "no run" in factory_history.older_run_by_address(many_runs(1), {}, "nope").lower()


def test_the_last_runs_are_small_bars_with_a_label_and_a_hatch_for_a_bad_outcome() -> None:
    runs = factory_history.group_into_runs(
        many_runs(12) + [event("issue_parked", "2026-11-12T02:00:00Z", seat="x") | {"run": "2026-11-01T01:00:00Z"}]
    )

    bars = factory_history.recent_runs_in_html(runs)

    assert bars.count('class="run-bar"') == factory_history.RECENT_RUNS_SHOWN
    assert "<text" in bars and "done" in bars
    assert "<pattern" in bars  # outcome is not told by color alone


def test_the_first_load_of_a_log_three_times_todays_size_stays_within_the_limit() -> None:
    entries = many_runs(90)  # about 1,200 entries: three times a log of roughly 400
    assert len(entries) >= 1200

    started = time.perf_counter()
    factory_history.fragment_in_html(entries, {})
    seconds = time.perf_counter() - started

    assert seconds < factory_history.FIRST_LOAD_LIMIT_IN_SECONDS


def test_two_fragments_made_from_one_read_are_equal_with_folded_runs() -> None:
    assert factory_history.fragment_in_html(many_runs(5), {}) == factory_history.fragment_in_html(many_runs(5), {})

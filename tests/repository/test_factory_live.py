"""Tests for the factory's live views: the history page's event stream and the watch's redraw on change
(goodall-g6t.3).

The outside-in tests run `factory.py view` and `factory.py watch` as separate processes against the stand-in
Beads (see `factory_workspace.py`), change what the stand-in holds, and wait for the change to appear. The unit
tests drive the change watcher with a signature of their own.
"""

from __future__ import annotations

import http.client
import json
import re
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from factory_workspace import FACTORY_COMMAND, FactoryWorkspace

sys.path.insert(0, str(FACTORY_COMMAND.parent))
import factory_changes  # noqa: E402
import factory_history  # noqa: E402
import factory_refresher  # noqa: E402

RUN = "2026-12-07T09:00:00Z"
WITHIN_THREE_SECONDS = 3.0


@pytest.fixture
def workspace(tmp_path: Path) -> FactoryWorkspace:
    workspace = FactoryWorkspace(tmp_path)
    workspace.install_tmux()
    workspace.install_gh()
    workspace.make_repository()
    workspace.add_issue("goodall-aaa", title="Fix the thing")
    workspace.add_log_entry(kind="event", event="run_started", run=RUN, at=RUN)
    return workspace


class EventStream:
    """A browser's `EventSource`: opens /events and collects the events the server sends, in a thread."""

    def __init__(self, port: int, headers: dict[str, str] | None = None) -> None:
        self.connection = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
        self.connection.request("GET", "/events", headers=headers or {})
        self.response = self.connection.getresponse()
        self.pages: list[dict[str, object]] = []
        self.lines: list[str] = []
        self.lock = threading.Lock()
        if self.response.status == 200:
            threading.Thread(target=self.collect, daemon=True).start()

    def collect(self) -> None:
        event_name = ""
        try:
            while True:
                raw = self.response.fp.readline()
                if not raw:
                    return
                line = raw.decode().rstrip("\n")
                with self.lock:
                    self.lines.append(line)
                    if line.startswith("event: "):
                        event_name = line[len("event: ") :]
                    elif line.startswith("data: ") and event_name == "page":
                        self.pages.append(json.loads(line[len("data: ") :]))
        except (OSError, ValueError):
            return

    def wait_for_page_with(self, text: str, seconds: float) -> bool:
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            with self.lock:
                if any(text in str(page["html"]) for page in self.pages):
                    return True
            time.sleep(0.05)
        return False

    def close(self) -> None:
        self.connection.close()


def start_viewing(workspace: FactoryWorkspace, folder: Path | None = None) -> tuple[subprocess.Popen[str], int]:
    process = subprocess.Popen(
        [sys.executable, str(FACTORY_COMMAND), "view", "--port", "0"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        cwd=folder or workspace.base_directory,
        env=workspace.environment(),
    )
    assert process.stdout is not None
    address = process.stdout.readline().split("is at ")[1].split(" ")[0]
    return process, int(address.rsplit(":", 1)[1].rstrip("/"))


def stop(process: subprocess.Popen[str]) -> None:
    process.terminate()
    process.wait(timeout=10)


def test_an_event_the_factory_logs_appears_on_an_open_history_page_within_three_seconds(
    workspace: FactoryWorkspace,
) -> None:
    process, port = start_viewing(workspace)
    try:
        stream = EventStream(port)
        assert stream.wait_for_page_with("Runs, newest first", seconds=20)

        workspace.add_log_entry(
            kind="event", event="issue_taken", run=RUN, at=RUN, seat="capture", issue_id="goodall-aaa", attempt=1
        )

        assert stream.wait_for_page_with("goodall-aaa (Fix the thing)", WITHIN_THREE_SECONDS)
        stream.close()
    finally:
        stop(process)


def test_a_still_factory_starts_no_bd_call_while_a_page_is_open(workspace: FactoryWorkspace) -> None:
    process, port = start_viewing(workspace)
    try:
        stream = EventStream(port)
        assert stream.wait_for_page_with("Runs, newest first", seconds=20)
        time.sleep(1)
        workspace.forget_bd_calls()

        time.sleep(8)

        assert workspace.bd_calls() == []
        stream.close()
    finally:
        stop(process)


def test_many_open_pages_share_one_reader(workspace: FactoryWorkspace) -> None:
    process, port = start_viewing(workspace)
    try:
        streams = [EventStream(port) for _ in range(4)]
        for stream in streams:
            assert stream.wait_for_page_with("Runs, newest first", seconds=20)
        time.sleep(1)
        workspace.forget_bd_calls()

        workspace.add_log_entry(
            kind="event", event="issue_taken", run=RUN, at=RUN, seat="capture", issue_id="goodall-aaa", attempt=1
        )
        for stream in streams:
            assert stream.wait_for_page_with("goodall-aaa (Fix the thing)", WITHIN_THREE_SECONDS)

        # One read is three calls to Beads however many pages are open.
        assert len(workspace.bd_calls()) <= 6
        for stream in streams:
            stream.close()
    finally:
        stop(process)


def test_the_event_stream_refuses_another_host_and_another_origin(workspace: FactoryWorkspace) -> None:
    process, port = start_viewing(workspace)
    try:
        for headers in ({"Host": "evil.example"}, {"Origin": "http://evil.example"}):
            connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            connection.request("GET", "/events", headers=headers)
            assert connection.getresponse().status == 403
            connection.close()
    finally:
        stop(process)


def test_a_page_that_reconnects_is_sent_the_current_page_at_once(workspace: FactoryWorkspace) -> None:
    process, port = start_viewing(workspace)
    try:
        first = EventStream(port)
        assert first.wait_for_page_with("Runs, newest first", seconds=20)
        first.close()
        workspace.add_log_entry(
            kind="event", event="issue_taken", run=RUN, at=RUN, seat="capture", issue_id="goodall-aaa", attempt=1
        )
        time.sleep(WITHIN_THREE_SECONDS)

        second = EventStream(port, headers={"Last-Event-ID": "1"})

        assert second.wait_for_page_with("goodall-aaa (Fix the thing)", seconds=2)
        second.close()
    finally:
        stop(process)


def test_the_page_opens_the_stream_and_leaves_alone_what_the_owner_is_typing() -> None:
    latest = factory_refresher.Latest(
        value=factory_history.PageData(entries=[], details={}, ready=[], triage_labels=[], waiting=[]), read_at=100.0
    )

    page = factory_history.page_from_latest(latest, switch="", now=101.0)

    assert 'id="live"' in page
    assert 'new EventSource("/events")' in page
    assert "defaultValue" in page  # an edited field holds the update back
    assert 'data-read-at="100.0"' in page


# --- The change watcher -------------------------------------------------------------------------------


class ReadProblem(Exception):
    pass


def watcher_over(
    signatures: list[object], reads: list[str] | None = None, **timings: float
) -> tuple[factory_changes.ChangeWatcher, factory_refresher.Refresher[str], list[str]]:
    """A watcher whose signature is `signatures[-1]`, changed by the test, over a refresher counting its reads."""
    reads_made: list[str] = reads if reads is not None else []

    def read() -> str:
        reads_made.append("read")
        return "value"

    refresher = factory_refresher.Refresher(read, (ReadProblem,))
    default_timings = {
        "seconds_between_checks": 0.02,
        "seconds_between_reads": 0.0,
        "seconds_before_a_heartbeat": 1000.0,
        "seconds_before_a_retry": 1000.0,
    }
    default_timings.update(timings)
    watcher = factory_changes.ChangeWatcher(refresher, lambda: signatures[-1], **default_timings)
    return watcher, refresher, reads_made


def wait_until(condition: object, seconds: float = 2.0) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if condition():  # type: ignore[operator]
            return True
        time.sleep(0.01)
    return False


def test_the_watcher_reads_once_at_the_start_and_again_only_when_the_signature_changes() -> None:
    signatures: list[object] = ["a"]
    watcher, _refresher, reads = watcher_over(signatures)
    watcher.start()
    try:
        assert wait_until(lambda: len(reads) == 1)
        time.sleep(0.3)
        assert len(reads) == 1

        signatures.append("b")

        assert wait_until(lambda: len(reads) == 2)
        time.sleep(0.3)
        assert len(reads) == 2
    finally:
        watcher.stop()


class ThreadInterruptedAsItStarts(threading.Thread):
    """A thread whose `start` is hit by Ctrl-C before Python's own start runs, as a person's Ctrl-C can be."""

    def start(self) -> None:
        signal.raise_signal(signal.SIGINT)
        super().start()


def test_ctrl_c_while_the_watcher_starts_arrives_once_its_thread_has_started() -> None:
    """Ctrl-C inside `Thread.start` can leave its lock half released, so the view ended with "release unlocked
    lock" in place of stopping (goodall-6z9x). The watcher holds Ctrl-C back until the thread has started."""
    before = signal.signal(signal.SIGINT, signal.default_int_handler)
    watcher, _refresher, _reads = watcher_over(["a"])
    watcher.thread = ThreadInterruptedAsItStarts(target=watcher.run, daemon=True)
    try:
        with pytest.raises(KeyboardInterrupt):
            watcher.start()
        assert watcher.thread.is_alive()
    finally:
        watcher.stop()
        signal.signal(signal.SIGINT, before)


def test_the_watcher_reads_again_after_a_heartbeat_with_no_change() -> None:
    watcher, _refresher, reads = watcher_over(["a"], seconds_before_a_heartbeat=0.2)
    watcher.start()
    try:
        assert wait_until(lambda: len(reads) >= 3)
    finally:
        watcher.stop()


def test_the_watcher_reads_no_more_often_than_its_smallest_gap() -> None:
    signatures: list[object] = ["a"]
    watcher, _refresher, reads = watcher_over(signatures, seconds_between_reads=0.5)
    watcher.start()
    try:
        assert wait_until(lambda: len(reads) == 1)
        signatures.append("b")
        time.sleep(0.2)
        assert len(reads) == 1
        assert wait_until(lambda: len(reads) == 2)
    finally:
        watcher.stop()


def test_a_change_made_while_a_read_runs_is_read_after_it() -> None:
    signatures: list[object] = ["a"]
    release = threading.Event()
    reads: list[str] = []

    def read() -> str:
        reads.append("read")
        release.wait(timeout=5)
        return "value"

    refresher = factory_refresher.Refresher(read, (ReadProblem,))
    watcher = factory_changes.ChangeWatcher(
        refresher,
        lambda: signatures[-1],
        seconds_between_checks=0.02,
        seconds_between_reads=0.0,
        seconds_before_a_heartbeat=1000.0,
        seconds_before_a_retry=1000.0,
    )
    watcher.start()
    try:
        assert wait_until(lambda: len(reads) == 1)
        signatures.append("b")
        time.sleep(0.2)
        release.set()

        assert wait_until(lambda: len(reads) == 2)
    finally:
        release.set()
        watcher.stop()


def test_a_failed_read_is_tried_again_after_the_retry_wait() -> None:
    attempts: list[str] = []

    def read() -> str:
        attempts.append("read")
        raise ReadProblem("Beads is busy.")

    refresher = factory_refresher.Refresher(read, (ReadProblem,))
    watcher = factory_changes.ChangeWatcher(
        refresher,
        lambda: "a",
        seconds_between_checks=0.02,
        seconds_between_reads=0.0,
        seconds_before_a_heartbeat=1000.0,
        seconds_before_a_retry=0.2,
    )
    watcher.start()
    try:
        assert wait_until(lambda: len(attempts) >= 3)
    finally:
        watcher.stop()


def test_the_signature_changes_when_beads_writes_and_not_when_it_is_read(tmp_path: Path) -> None:
    journal_folder = tmp_path / "embeddeddolt" / "goodall" / ".dolt" / "noms"
    journal_folder.mkdir(parents=True)
    journal = journal_folder / "vvvv"
    journal.write_bytes(b"1234")

    before = factory_changes.beads_signature(tmp_path)
    journal.touch()  # a read changes the file's time, as it does in the real database
    after_a_read = factory_changes.beads_signature(tmp_path)
    journal.write_bytes(b"1234567")
    after_a_write = factory_changes.beads_signature(tmp_path)

    assert before == after_a_read
    assert before != after_a_write


def test_a_missing_beads_folder_gives_an_empty_signature(tmp_path: Path) -> None:
    assert factory_changes.beads_signature(tmp_path / "nowhere") == ()


# --- The watch ----------------------------------------------------------------------------------------


class WatchProcess:
    def __init__(self, workspace: FactoryWorkspace) -> None:
        self.process = subprocess.Popen(
            [sys.executable, str(FACTORY_COMMAND), "watch"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            cwd=workspace.working_directory,
            env=workspace.environment(),
        )
        self.output = ""
        self.lock = threading.Lock()
        threading.Thread(target=self.collect, daemon=True).start()

    def collect(self) -> None:
        assert self.process.stdout is not None
        while True:
            character = self.process.stdout.read(1)
            if not character:
                return
            with self.lock:
                self.output += character

    def text(self) -> str:
        with self.lock:
            return self.output

    def stop(self) -> None:
        self.process.terminate()
        self.process.wait(timeout=10)


def test_watch_shows_a_seats_change_of_state_within_three_seconds(workspace: FactoryWorkspace) -> None:
    watching = WatchProcess(workspace)
    try:
        assert wait_until(lambda: "capture" in watching.text(), 20)

        workspace.add_issue("goodall-bbb", title="Queued work", assignee="capture", labels=["ready-for-agent"])

        # The seat table shows the queue's length in its own column (goodall-g6t.6.2), not each title.
        assert wait_until(
            lambda: any(
                line.startswith("capture") and line.split()[-1] == "1" for line in watching.text().splitlines()
            ),
            WITHIN_THREE_SECONDS + 1,
        )
    finally:
        watching.stop()


def test_watch_writes_nothing_while_the_factory_is_still(workspace: FactoryWorkspace) -> None:
    watching = WatchProcess(workspace)
    try:
        assert wait_until(lambda: "Waiting on you" in watching.text(), 20)
        time.sleep(1)
        before = watching.text()

        time.sleep(6)

        # The first line's clock ticks on purpose (goodall-g6t.4), so the screen is redrawn each
        # few seconds. Every redraw must still show the same body under its "As of" line.
        bodies = {screen.strip() for screen in re.split(r"^As of [^\n]*\n", watching.text(), flags=re.M)}
        bodies = {body for body in bodies if body and "Reading Beads" not in body}  # the first frame, before a read
        assert len(bodies) == 1, before
    finally:
        watching.stop()

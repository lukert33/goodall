"""Notice cheaply that something changed, and read again only then (goodall-g6t.3).

Why this exists. The factory's two views used to read Beads on a timer: `watch` every five seconds
whether or not anything had changed, and the history page only when a request found its last read
old. Each read is three `bd` processes that take Beads' database lock, so a view left open for
hours kept the lock busy for nothing, and the history page still showed nothing new until the owner
reloaded it. A `ChangeWatcher` checks a signature that costs no `bd` call and asks its `Refresher`
for a read only when the signature changed, or when a heartbeat is due.

Who calls it. `factory_history.make_factory_server`, one for all the browser tabs open against the
server, and `factory_watch.watch`.

Design decisions a reader would otherwise have to reverse-engineer:

- The signature is the sizes of the files in Beads' own Dolt database folder, plus the times of the
  factory's run and stop files. The database is an append-only journal: a write makes it larger, and
  a read does not. The files' modification times and `.beads/last-touched` change on every read (checked
  by hand against bd 1.3.4 on 2026-12-08), so they would make each read look like a change and the
  views would read in a loop. The size is a hint, not a proof: the heartbeat catches whatever it
  misses, such as a change on GitHub, which the list of what waits on the owner also shows.
- Beads' folder is found with `bd where`, once. When that fails, the signature is empty and only the
  heartbeat reads, so a view still works, only slower to notice.
- Beads' events journal (`bd events`) was not used: it is off by default and turning it on writes
  every change twice. `bd serve` was not tried: it is a second long-lived process holding the
  database open, and the size check needs neither. Both can replace `beads_signature` later without
  changing the callers.
- A read is asked for at most once in `seconds_between_reads`, so a burst of writes (the factory
  logs several entries in a pass) is read once, a moment after it ends. A change that arrives while
  a read runs is not lost: the signature is remembered only when a read was actually started.
- While nothing changes, the reads are the heartbeat alone: every `SECONDS_BEFORE_A_HEARTBEAT` a
  `ChangeWatcher` asks its refresher to read. Each `factory.py watch` process and the history server
  has its own `ChangeWatcher`, but their reads take the snapshot of Beads through one file
  (`factory_shared_snapshot`, goodall-055d), which a view rewrites only when it is more than 10 seconds
  old or Beads changed since. So the views together start three `bd` calls at most once in 10 seconds,
  however many panes are open.
- It runs under the Mac's own `python3`, so it is standard library only.
"""

from __future__ import annotations

import signal
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import factory_refresher
import factory_runner
import seat

SECONDS_BETWEEN_CHECKS = 0.5
SECONDS_BETWEEN_READS = 1.0
SECONDS_BEFORE_A_HEARTBEAT = 30.0
SECONDS_BEFORE_A_RETRY = 5.0

Signature = tuple[object, ...]


def beads_folder() -> Path | None:
    """Where Beads keeps its database, from `bd where`, or None when it cannot say."""
    succeeded, output, _complaint = seat.run_bd(["where"])
    if not succeeded:
        return None
    lines = output.strip().splitlines()
    if not lines:
        return None
    return Path(lines[0].strip())


def beads_signature(folder: Path | None) -> Signature:
    """The name and size of every file in Beads' Dolt database, which changes when something is written.

    Empty when the folder or the database is not there.
    """
    if folder is None:
        return ()
    sizes: list[object] = []
    for database_file in sorted(folder.glob("embeddeddolt/*/.dolt/noms/*")):
        try:
            if database_file.is_file():
                sizes.append((database_file.name, database_file.stat().st_size))
        except OSError:
            continue
    return tuple(sizes)


def file_signature(path: Path) -> object:
    """When a file last changed and how large it is, or None when it is not there."""
    try:
        stat = path.stat()
    except OSError:
        return None
    return (stat.st_mtime_ns, stat.st_size)


def signature_of_the_factory() -> Callable[[], Signature]:
    """The signature both views use: Beads' database, and the factory's run and stop files.

    The folders are found on the first call, which is made in the change watcher's own thread, because
    `bd where` can take as long as any `bd` call while another process holds the database, and a view must
    draw before that. They are found once: finding the factory's folder runs `git`, which a check twice a
    second must not. A folder that cannot be found leaves its part of the signature empty, and the heartbeat
    reads.
    """
    found: dict[str, Path | None] = {}

    def find_the_folders() -> None:
        found["beads"] = beads_folder()
        found["run"] = None
        found["stop"] = None
        try:
            found["run"] = factory_runner.run_file()
            found["stop"] = factory_runner.stop_file()
        except factory_runner.RunnerProblem:
            pass

    def signature() -> Signature:
        if not found:
            find_the_folders()
        run_file = found["run"]
        stop_file = found["stop"]
        return (
            beads_signature(found["beads"]),
            file_signature(run_file) if run_file else None,
            file_signature(stop_file) if stop_file else None,
        )

    return signature


class ChangeWatcher:
    """Asks a refresher to read when a cheap signature changes, and on a heartbeat, in a thread."""

    def __init__(
        self,
        refresher: factory_refresher.Refresher[Any],
        signature: Callable[[], object],
        seconds_between_checks: float = SECONDS_BETWEEN_CHECKS,
        seconds_between_reads: float = SECONDS_BETWEEN_READS,
        seconds_before_a_heartbeat: float = SECONDS_BEFORE_A_HEARTBEAT,
        seconds_before_a_retry: float = SECONDS_BEFORE_A_RETRY,
    ) -> None:
        self.refresher = refresher
        self.signature = signature
        self.seconds_between_checks = seconds_between_checks
        self.seconds_between_reads = seconds_between_reads
        self.seconds_before_a_heartbeat = seconds_before_a_heartbeat
        self.seconds_before_a_retry = seconds_before_a_retry
        self.stopped = threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True)

    def start(self) -> None:
        """Start the thread with Ctrl-C held back, then let it through.

        `Thread.start` waits on a lock of its own. A Ctrl-C that lands inside that wait can leave the lock half
        released, and leaving the wait then raises "release unlocked lock" in place of the `KeyboardInterrupt`
        that ends a view cleanly (goodall-6z9x). A Ctrl-C held back by the signal mask is delivered the moment
        the mask is lifted, so it still ends the view, only a few microseconds later. The new thread inherits
        the mask, which costs nothing: Python handles every signal in the main thread.
        """
        held_back = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGINT})
        try:
            self.thread.start()
        finally:
            signal.pthread_sigmask(signal.SIG_SETMASK, held_back)

    def stop(self) -> None:
        """Ask the thread to end. It is a daemon and may be inside a slow `bd` call, so it is not waited for:
        Ctrl-C must end a view at once."""
        self.stopped.set()

    def run(self) -> None:
        last_signature: object = object()  # equal to no signature, so the first check reads
        last_read_started = float("-inf")
        while not self.stopped.is_set():
            now = time.monotonic()
            current = self.signature()
            since_last_read = now - last_read_started
            latest = self.refresher.latest()
            due = (
                current != last_signature
                or since_last_read >= self.seconds_before_a_heartbeat
                or (bool(latest.failure) and since_last_read >= self.seconds_before_a_retry)
            )
            if due and since_last_read >= self.seconds_between_reads and self.refresher.read_in_background():
                last_signature = current
                last_read_started = now
            self.stopped.wait(self.seconds_between_checks)

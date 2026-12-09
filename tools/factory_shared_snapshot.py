"""One read of Beads shared by every factory view on this Mac, through a file (goodall-055d).

Why this exists. `factory_changes` makes one view read Beads no more than once in 30 seconds when
nothing changes, but each `factory.py watch` pane and the history server has a `ChangeWatcher` of its
own, so ten panes meant ten snapshots (three `bd` calls each, taking Beads' database lock) in every
window. The goodall-g6t.3 acceptance asked for at most one `bd` call in 10 seconds however many views
are open. The views now take their snapshot through a file in the factory's folder: whichever view
finds the file too old reads Beads and rewrites it, and the others read the file.

Who calls it. `factory_watch.gather` and `factory_history.read_page_data`, in place of
`factory_snapshot.take`. The commands that read once and exit (`status`, `waiting`) still call
`factory_snapshot.take`, so they always see Beads as it is.

Design decisions a reader would otherwise have to reverse-engineer:

- A file, not a request to the history server. A view that asks the server needs the server running,
  a port to find, and proof that whoever answers on it is ours (ADR 0016: every macOS user shares the
  ports; ADR 0011 allows only credential-free requests, through the runner). A file in `.git` needs
  none of that, and works with no history server running.
- The file is usable when it is younger than `SECONDS_A_SNAPSHOT_IS_SHARED` and was read at the same
  signature (`factory_changes`) the reader sees now. Age alone would hide a change: a view told by its
  `ChangeWatcher` that Beads changed would be given the snapshot from before the change, and would not
  look again until its heartbeat. The signature is taken before a read starts, so a change that arrives
  during the read makes the file unusable at once.
- The signature is stored as JSON and compared after the same round trip, so a tuple and the list it
  becomes on reading are equal.
- `read_at` comes from the file, not from the moment a view read it, so the age line of `watch` and its
  STALE marker (goodall-g6t.4) tell how old the data is, however it reached the view.
- Readers take turns on a lock (`fcntl.flock` on a second file, released by the operating system when a
  process dies, so a crash leaves no stale lock). A reader that waited checks the file again before it
  reads: the reader ahead of it has usually just written it. A lock that cannot be had in
  `SECONDS_TO_WAIT_FOR_A_READER` is read around, so a hung reader cannot freeze the other views.
- The file is written to a temporary name and renamed over the old one, so a reader never sees half a
  file. A file that is missing, damaged, of another version or not the shape of a snapshot is read around
  and rewritten. A file that cannot be written is ignored: the view still has its own snapshot.
- A failed read raises and leaves the file as it was: the last good snapshot stays for anyone whose own
  signature still matches, and each view keeps its own last good screen (`factory_refresher`).
- What each working session did last stays a local read of its output file (`factory_activity`): it is not
  in the snapshot.
- Standard library only, as every factory tool, because it runs under the Mac's own `python3`.
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import time
from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass
from pathlib import Path

import factory_snapshot

FILE_NAME = "shared-snapshot.json"
LOCK_NAME = "shared-snapshot.lock"
VERSION = 1
# The most that views together ask Beads for a snapshot: one in this many seconds while nothing changes.
SECONDS_A_SNAPSHOT_IS_SHARED = 10.0
SECONDS_TO_WAIT_FOR_A_READER = 60.0
SECONDS_BETWEEN_LOCK_TRIES = 0.05


@dataclass
class Shared:
    """A snapshot and when it was read from Beads, in `time.time()` seconds, by whichever view read it."""

    snapshot: factory_snapshot.Snapshot
    read_at: float


def through_json(value: object) -> object:
    """The value as it would read back from the file, so tuples and lists compare equal."""
    return json.loads(json.dumps(value))


def snapshot_from(document: object) -> factory_snapshot.Snapshot | None:
    """A snapshot from what the file's `snapshot` holds, or None when it is not the shape of one."""
    if not isinstance(document, dict):
        return None
    issues = document.get("issues")
    ready = document.get("ready")
    seat_comments = document.get("seat_comments")
    log_entries = document.get("log_entries")
    if not (
        isinstance(issues, dict)
        and isinstance(ready, list)
        and isinstance(seat_comments, dict)
        and isinstance(log_entries, list)
    ):
        return None
    return factory_snapshot.Snapshot(issues=issues, ready=ready, seat_comments=seat_comments, log_entries=log_entries)


def read_the_file(folder: Path) -> tuple[Shared, object] | None:
    """What the file holds, with the signature it was read at, or None when it is not there or not usable."""
    try:
        document = json.loads((folder / FILE_NAME).read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(document, dict) or document.get("version") != VERSION or "signature" not in document:
        return None
    read_at = document.get("read_at")
    if isinstance(read_at, bool) or not isinstance(read_at, (int, float)):
        return None
    snapshot = snapshot_from(document.get("snapshot"))
    if snapshot is None:
        return None
    return Shared(snapshot, float(read_at)), document["signature"]


def usable_file(folder: Path, signature: object, now: float) -> Shared | None:
    """The file's snapshot when it is young enough and was read at this signature, else None."""
    found = read_the_file(folder)
    if found is None:
        return None
    shared, file_signature = found
    age = now - shared.read_at
    if age < 0 or age >= SECONDS_A_SNAPSHOT_IS_SHARED or file_signature != signature:
        return None
    return shared


def write_the_file(folder: Path, shared: Shared, signature: object) -> None:
    """Replace the file whole. A problem writing it is ignored: the caller has its snapshot either way."""
    document = {
        "version": VERSION,
        "read_at": shared.read_at,
        "signature": signature,
        "snapshot": asdict(shared.snapshot),
    }
    temporary = folder / f"{FILE_NAME}.{os.getpid()}.tmp"
    try:
        temporary.write_text(json.dumps(document))
        os.replace(temporary, folder / FILE_NAME)
    except OSError:
        with contextlib.suppress(OSError):
            temporary.unlink()


@contextlib.contextmanager
def readers_taking_turns(folder: Path) -> Iterator[None]:
    """Hold the lock for one read, or go on without it after `SECONDS_TO_WAIT_FOR_A_READER`."""
    try:
        lock_file = open(folder / LOCK_NAME, "a")  # noqa: SIM115 - closed in the finally below
    except OSError:
        yield
        return
    try:
        give_up_at = time.monotonic() + SECONDS_TO_WAIT_FOR_A_READER
        while True:
            try:
                fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() >= give_up_at:
                    break
                time.sleep(SECONDS_BETWEEN_LOCK_TRIES)
        yield
    finally:
        lock_file.close()  # closing releases the lock


def take(
    folder: Path,
    signature: Callable[[], object],
    read: Callable[[], factory_snapshot.Snapshot] = factory_snapshot.take,
    now: Callable[[], float] = time.time,
) -> Shared:
    """The snapshot another view read a moment ago when there is one, else read Beads and share it.

    `signature` is `factory_changes`' signature of the factory. Raises what `read` raises.
    """
    current = through_json(signature())
    reused = usable_file(folder, current, now())
    if reused is not None:
        return reused
    with readers_taking_turns(folder):
        current = through_json(signature())  # a reader ahead of us may have taken a while
        reused = usable_file(folder, current, now())
        if reused is not None:
            return reused
        snapshot = read()
        shared = Shared(snapshot, now())
        write_the_file(folder, shared, current)
        return shared

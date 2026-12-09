"""Read in the background and keep the last good result, so a view never waits on Beads (goodall-g6t.2).

Why this exists. A read of Beads for the factory's views takes seconds when another process holds
its database lock, and the first one used to take tens of seconds. While it ran, `factory.py watch`
showed a blank terminal and the history page showed nothing. A view now draws at once from what it
already holds, asks for a fresh read, and draws again when that read ends: serve the copy you have,
refresh behind it.

Who calls it. `factory_watch.watch`, which asks for a read before each redraw and waits for it, and
`factory_history.make_factory_server`, whose pages are answered from the last read while the next
one runs.

Design decisions a reader would otherwise have to reverse-engineer:

- One read at a time. A request made while a read runs starts no second one: the views would only
  queue up on Beads' lock behind each other, and slow the factory's own loop and the seats.
- A failed read keeps the last good value. The view shows it with a line that says the read failed
  and when, because the owner leaves a view open for hours and a busy database is usually brief.
- Any error a read raises is kept as a failure, not only the problems the caller names. The read
  runs in a thread of its own: an error left to escape would end that thread silently, and the view
  would wait for a read that never ends. The kinds the caller names are shown in their own words;
  any other is shown with its type, since it is a bug to fix.
- `read_at_of` lets a value say when its data was really read. A view that took its snapshot from the file
  other views share (`factory_shared_snapshot`) was handed data read some seconds ago, and its age line
  and STALE marker must count from then, not from when this view got it.
- It runs under the Mac's own `python3`, as every factory tool does, so it
  uses `Generic` and `TypeVar` rather than the newer type parameter syntax.
- The reading thread is a daemon. When the owner presses Ctrl-C the program ends at once, without
  waiting for a `bd` call that may take seconds more.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Generic, TypeVar

Value = TypeVar("Value")


@dataclass
class Latest(Generic[Value]):  # noqa: UP046 - the Mac's own python3 has no type parameters
    """What a view can draw from now. Times are `time.time()` seconds; None until the first such read."""

    value: Value | None = None
    read_at: float | None = None
    failure: str = ""
    failed_at: float | None = None
    reads_finished: int = 0
    reading: bool = False


class Refresher(Generic[Value]):  # noqa: UP046 - as for Latest
    """Runs `read` in a background thread when asked, and keeps the last value it gave."""

    def __init__(
        self,
        read: Callable[[], Value],
        expected_problems: tuple[type[Exception], ...],
        read_at_of: Callable[[Value], float | None] | None = None,
    ) -> None:
        self.read = read
        self.expected_problems = expected_problems
        self.read_at_of = read_at_of
        self.state: Latest[Value] = Latest()
        self.changed = threading.Condition()

    def latest(self) -> Latest[Value]:
        """A copy of what is held now, so a caller can draw from it while the next read changes it."""
        with self.changed:
            return Latest(
                value=self.state.value,
                read_at=self.state.read_at,
                failure=self.state.failure,
                failed_at=self.state.failed_at,
                reads_finished=self.state.reads_finished,
                reading=self.state.reading,
            )

    def read_in_background(self) -> bool:
        """Start a read unless one is running. Returns at once; True when this call started one."""
        with self.changed:
            if self.state.reading:
                return False
            self.state.reading = True
        threading.Thread(target=self.read_once, daemon=True).start()
        return True

    def read_once(self) -> None:
        value: Value | None = None
        failure = ""
        try:
            value = self.read()
        except self.expected_problems as problem:
            failure = str(problem)
        except Exception as problem:  # noqa: BLE001 - kept as a failure; see the module docstring
            failure = f"{type(problem).__name__}: {problem}"
        with self.changed:
            if failure:
                self.state.failure = failure
                self.state.failed_at = time.time()
            else:
                self.state.value = value
                self.state.read_at = time.time()
                if self.read_at_of is not None and value is not None:
                    self.state.read_at = self.read_at_of(value) or self.state.read_at
                self.state.failure = ""
                self.state.failed_at = None
            self.state.reads_finished += 1
            self.state.reading = False
            self.changed.notify_all()

    def wait_for_a_read_after(self, reads_finished_before: int, timeout_seconds: float) -> bool:
        """Wait until more than `reads_finished_before` reads have ended. False when the time runs out.

        The wait answers Ctrl-C: a signal interrupts it on the main thread.
        """
        with self.changed:
            return self.changed.wait_for(
                lambda: self.state.reads_finished > reads_finished_before, timeout=timeout_seconds
            )

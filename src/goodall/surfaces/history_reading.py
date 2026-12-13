"""Reading the history on this Mac while the setup page is already open (goodall-kei4).

`goodall onboard` used to read every agent session on the Mac before it
opened its page, and the person saw nothing for a minute or more. Now the
page opens first, and this module reads the history on a thread of its own
while the page shows a progress bar.

Who calls it: goodall.surfaces.setup_page, once for each `goodall onboard`.

How the page hears of progress, with nothing listening behind it
(ADR 0030) and no network call (ADR 0011): the page is a file, and a page
opened from a file can load another file beside it as a script. This module
keeps two such files in the page's own private folder:

- `goodall-history-progress.js` holds `window.goodallHistoryProgress`: the
  stage (`looking`, `reading`, `preparing`, `ready` or `failed`) and, while
  reading, how many sessions are read of how many. The page loads it again
  every second or so.
- `goodall-history.js` holds `window.goodallHistory`, the same document
  `history_share.history_for_page` makes, once it is ready.

Decisions a reader would otherwise reverse-engineer:

- Each file is written whole to a new name and renamed over the old one, so
  a page that loads it in the middle of a write sees the old file or the
  new one, never half of one.
- Writes of progress are at most a few a second; reading reports once for
  every session, thousands of times.
- A failed reading says only that it failed. An error's message can quote a
  transcript, and the page is in a browser that goodall does not control.
- Both files are as private as the page (goodall.surfaces.pages.PRIVATE_FILE):
  the history file holds transcript text, and the folder is removed when
  `goodall onboard` ends.
- The thread is a daemon: when the person presses Control-C, nothing waits
  for a reading to finish.
"""

import json
import os
import threading
import time
from collections.abc import Callable
from pathlib import Path

PROGRESS_FILE_NAME = "goodall-history-progress.js"
HISTORY_FILE_NAME = "goodall-history.js"

# What the page reads these from; they are the names the page's script uses too (setup_page.html).
PROGRESS_VARIABLE = "goodallHistoryProgress"
HISTORY_VARIABLE = "goodallHistory"

PRIVATE_FILE = 0o600

# (stage, done, total): `done` and `total` count sessions while the stage is "reading", and are 0 otherwise.
ReportProgress = Callable[[str, int, int], None]


class HistoryReading:
    """One reading of the history, on its own thread, written as files in the page's folder."""

    def __init__(
        self,
        folder: Path,
        read: Callable[[ReportProgress], dict[str, object]],
        seconds_between_writes: float = 0.25,
    ) -> None:
        self.folder = folder
        self.read = read
        self.seconds_between_writes = seconds_between_writes
        self.last_written_at: float | None = None
        self.last_stage = ""
        self.thread = threading.Thread(target=self.run, name="goodall-history-reading", daemon=True)

    def write_first_progress(self) -> None:
        """Say that goodall is looking, before the page opens, so the page's first load finds a file."""
        self.write_progress("looking", 0, 0)

    def start(self) -> None:
        """Begin reading. Returns at once."""
        self.write_first_progress()
        self.thread.start()

    def wait(self) -> None:
        """Return when the reading has ended. The setup page never waits; tests do."""
        self.thread.join()

    def run(self) -> None:
        """The thread's work: read, then write the history and say it is ready, or say it failed."""
        try:
            history = self.read(self.report)
            self.write_script(HISTORY_FILE_NAME, HISTORY_VARIABLE, history)
            self.write_progress("ready", 0, 0)
        except Exception:
            # Only that it failed is said (see the module docstring); the page then offers the other path.
            self.write_progress("failed", 0, 0)

    def report(self, stage: str, done: int, total: int) -> None:
        """Write the progress, unless the last write was a moment ago and the stage has not changed."""
        now = time.monotonic()
        too_soon = self.last_written_at is not None and now - self.last_written_at < self.seconds_between_writes
        if stage == self.last_stage and too_soon:
            return
        self.write_progress(stage, done, total)

    def write_progress(self, stage: str, done: int, total: int) -> None:
        self.last_stage = stage
        self.last_written_at = time.monotonic()
        self.write_script(PROGRESS_FILE_NAME, PROGRESS_VARIABLE, {"stage": stage, "done": done, "total": total})

    def write_script(self, file_name: str, variable: str, value: dict[str, object]) -> None:
        """Write `window.<variable> = <value>;` as `file_name`, whole, readable by this account only.

        A folder that is gone, because `goodall onboard` has ended, is not an
        error: nobody is left to read the file.
        """
        # ensure_ascii keeps the text plain, so no character can be misread when a browser loads the file.
        text = f"window.{variable} = {json.dumps(value, ensure_ascii=True)};\n"
        new_file = self.folder / f"{file_name}.writing"
        try:
            new_file.touch(mode=PRIVATE_FILE)
            new_file.chmod(PRIVATE_FILE)
            new_file.write_text(text, encoding="utf-8")
            os.replace(new_file, self.folder / file_name)
        except OSError:
            return

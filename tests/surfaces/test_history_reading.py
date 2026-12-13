"""Tests of the reading of the history behind the setup page (goodall-kei4).

The setup page opens before goodall has read the history on this Mac. A
thread reads it and writes two small script files next to the page, which the
page loads again and again to draw a progress bar, and then the history
itself. A page opened from a file has nothing listening behind it
(ADR 0030), and script files beside it are the one way it can hear.
"""

import json
import os
import stat
from pathlib import Path

from goodall.surfaces import history_reading


def value_in(script_file: Path, name: str) -> dict[str, object]:
    """The JSON a one-line script file assigns to `window.<name>`."""
    text = script_file.read_text()
    prefix = f"window.{name} = "
    assert text.startswith(prefix), text
    loaded: dict[str, object] = json.loads(text[len(prefix) :].rstrip().rstrip(";"))
    return loaded


def test_the_reading_starts_with_a_progress_file_that_says_goodall_is_looking(tmp_path: Path) -> None:
    started_reading = history_reading.HistoryReading(tmp_path, lambda report: {})

    started_reading.write_first_progress()

    progress = value_in(tmp_path / history_reading.PROGRESS_FILE_NAME, "goodallHistoryProgress")
    assert progress == {"stage": "looking", "done": 0, "total": 0}


def test_the_history_and_a_ready_progress_file_are_written_when_the_reading_ends(tmp_path: Path) -> None:
    def read(report: history_reading.ReportProgress) -> dict[str, object]:
        report("reading", 0, 2)
        report("reading", 2, 2)
        report("preparing", 0, 0)
        return {"first_day": "2026-12-01", "sessions": [], "days": []}

    reading = history_reading.HistoryReading(tmp_path, read)
    reading.start()
    reading.wait()

    history = value_in(tmp_path / history_reading.HISTORY_FILE_NAME, "goodallHistory")
    assert history["first_day"] == "2026-12-01"
    progress = value_in(tmp_path / history_reading.PROGRESS_FILE_NAME, "goodallHistoryProgress")
    assert progress["stage"] == "ready"


def test_the_progress_file_follows_the_reading_and_skips_updates_that_come_too_fast(tmp_path: Path) -> None:
    seen: list[dict[str, object]] = []

    def read(report: history_reading.ReportProgress) -> dict[str, object]:
        for done in range(0, 1001):
            report("reading", done, 1000)
            if done in (0, 500):
                seen.append(value_in(tmp_path / history_reading.PROGRESS_FILE_NAME, "goodallHistoryProgress"))
        return {}

    reading = history_reading.HistoryReading(tmp_path, read, seconds_between_writes=60)
    reading.start()
    reading.wait()

    # The first report is always written, so a bar can draw its total; the second, a moment later, is not.
    assert seen[0] == {"stage": "reading", "done": 0, "total": 1000}
    assert seen[1] == {"stage": "reading", "done": 0, "total": 1000}


def test_a_reading_that_stops_with_an_error_leaves_a_failed_progress_file_and_says_nothing_of_the_error(
    tmp_path: Path,
) -> None:
    def read(report: history_reading.ReportProgress) -> dict[str, object]:
        raise RuntimeError("secret text from a transcript")

    reading = history_reading.HistoryReading(tmp_path, read)
    reading.start()
    reading.wait()

    progress_file = tmp_path / history_reading.PROGRESS_FILE_NAME
    assert value_in(progress_file, "goodallHistoryProgress")["stage"] == "failed"
    assert "secret" not in progress_file.read_text()
    assert not (tmp_path / history_reading.HISTORY_FILE_NAME).exists()


def test_the_files_are_readable_by_this_account_only(tmp_path: Path) -> None:
    reading = history_reading.HistoryReading(tmp_path, lambda report: {"days": []})
    reading.start()
    reading.wait()

    for name in (history_reading.PROGRESS_FILE_NAME, history_reading.HISTORY_FILE_NAME):
        assert stat.S_IMODE(os.stat(tmp_path / name).st_mode) == 0o600


def test_a_folder_removed_while_reading_does_not_stop_the_reading_with_an_error(tmp_path: Path) -> None:
    gone = tmp_path / "gone"
    reading = history_reading.HistoryReading(gone, lambda report: {})

    reading.start()
    reading.wait()

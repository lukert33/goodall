"""The weekly usage reading, and the pause it can cause (goodall-y44a).

Why this exists. Seats run on the owner's subscription, so the limit that matters is the seven-day usage
window, not dollars. Past `USAGE_STOP_AT` the factory starts no new seat session; running sessions finish.

Where the number comes from. Each session's stream-json output
(`.git/goodall-factory/sessions/<id>.output.jsonl`) carries `rate_limit_event` lines with
`rate_limit_info.unifiedWindows.seven_day.utilization` (a fraction, 0.93 is 93%) and `resetsAt` (epoch
seconds). The lines carry no time of their own, so a reading is as new as its file's last write, and the
newest file's last event wins.

Design decisions a reader would otherwise reverse-engineer:

- A reading whose window has already reset, or that is older than `USAGE_READING_FRESH_FOR_SECONDS`, is
  not used: "start as today" is safer than a pause the owner cannot see the end of.
- Only the newest few files are read, because a pass runs every minute and the folder only grows.
- Standard library only; it imports `factory_settings` and nothing else of the factory, so the runner,
  the owner's list and `watch` can all import it.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path

import factory_settings

STOP_AT = factory_settings.USAGE_STOP_AT
FRESH_FOR_SECONDS = factory_settings.USAGE_READING_FRESH_FOR_SECONDS
MOST_FILES_READ = 5


@dataclass
class Reading:
    utilization: float  # a fraction: 0.93 is 93%
    resets_at: int  # epoch seconds
    read_at: float  # epoch seconds: when the file that held it was last written


def last_reading_in(path: Path) -> tuple[float, int] | None:
    """The last seven-day reading in one output file, as (utilization, resets_at), or None."""
    try:
        lines = path.read_text(errors="replace").splitlines()
    except OSError:
        return None
    found: tuple[float, int] | None = None
    for line in lines:
        if "rate_limit_event" not in line:
            continue
        try:
            message = json.loads(line)
            window = message["rate_limit_info"]["unifiedWindows"]["seven_day"]
            found = (float(window["utilization"]), int(window["resetsAt"]))
        except (json.JSONDecodeError, KeyError, TypeError, ValueError):
            continue  # a warning line that is not JSON, or an event without that window
    return found


def newest_reading(sessions_folder: Path, now: float | None = None) -> Reading | None:
    """The newest usable reading, or None when there is none that is recent and not past its reset."""
    if now is None:
        now = time.time()
    files: list[tuple[float, Path]] = []
    try:
        for path in sessions_folder.glob("*.output.jsonl"):
            files.append((path.stat().st_mtime, path))
    except OSError:
        return None
    files.sort(reverse=True)
    for modified_at, path in files[:MOST_FILES_READ]:
        if now - modified_at > FRESH_FOR_SECONDS:
            return None  # every later file is older still
        found = last_reading_in(path)
        if found is None:
            continue
        utilization, resets_at = found
        if resets_at <= now:
            return None  # the window has reset, so what it said no longer holds
        return Reading(utilization, resets_at, modified_at)
    return None


def is_paused(reading: Reading | None) -> bool:
    return reading is not None and reading.utilization > STOP_AT


def percent(fraction: float) -> str:
    return f"{round(fraction * 100)}%"


def reset_in_words(resets_at: int) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(resets_at))


def as_status(reading: Reading | None) -> dict[str, object]:
    """The reading in the shape `status --json` prints under `usage`."""
    return {
        "utilization": reading.utilization if reading else None,
        "resets_at": reset_in_words(reading.resets_at) if reading else "",
        "stop_at": STOP_AT,
        "paused": is_paused(reading),
    }


def pause_sentence(usage: dict[str, object]) -> str:
    """One sentence for a person: why starts are paused, and when they resume."""
    return (
        f"Weekly usage is at {percent(float(str(usage['utilization'])))}, past the {percent(STOP_AT)} stop, so no "
        f"new seat session starts until the window resets at {usage['resets_at']}. Running sessions finish."
    )

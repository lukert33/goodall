"""Writing a length of time out in words, for a sentence: `2 hours and 5 minutes`, `5 seconds`.

The owner, 2026-12-16: in sentences, write out "minutes", "seconds" and
"hours", and keep abbreviations such as "24 min" for labels and fact values,
like a timeline row or goodall logs' "Ended" fact. So a caller building a
sentence uses this module, and one building a label keeps its own short form
(goodall.capture.work_block_commands.describe_duration).

It lives in core because both capture and attribution build such sentences,
and capture may not import attribution (AGENTS.md, invariant 8). It is
standard library only, so the hook path may use it (invariant 7).

Called by goodall.capture (the work block's sentences and notifications, the
telemetry receiver's start problem) and goodall.attribution.timeline_gaps.
"""

from datetime import timedelta


def describe_time(duration: timedelta) -> str:
    """A length of time for a sentence, in whole minutes: `24 minutes`, `1 hour and 5 minutes`.

    Seconds are dropped: anything under a minute is `under a minute`, never
    `0 minutes`.
    """
    if duration < timedelta(minutes=1):
        return "under a minute"
    total_minutes = int(duration.total_seconds() // 60)
    hours, minutes = divmod(total_minutes, 60)
    if hours == 0:
        return counted(minutes, "minute")
    if minutes == 0:
        return counted(hours, "hour")
    return f"{counted(hours, 'hour')} and {counted(minutes, 'minute')}"


def describe_seconds(seconds: float) -> str:
    """A number of seconds for a sentence, such as a command's timeout: `1 second`, `0.5 seconds`."""
    if seconds == 1:
        return "1 second"
    return f"{seconds:g} seconds"


def counted(count: int, unit: str) -> str:
    """A count with its unit, made plural unless the count is one: `1 hour`, `5 minutes`."""
    if count == 1:
        return f"1 {unit}"
    return f"{count} {unit}s"


def written_out(duration: timedelta) -> str:
    """A length of time to the second, in words: `2 minutes and 5 seconds`, `1 hour and 30 seconds`."""
    whole_seconds = round(duration.total_seconds())
    hours, remainder = divmod(whole_seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    parts = []
    if hours > 0:
        parts.append(counted(hours, "hour"))
    if minutes > 0:
        parts.append(counted(minutes, "minute"))
    if seconds > 0 or not parts:
        parts.append(counted(seconds, "second"))
    if len(parts) == 1:
        return parts[0]
    return ", ".join(parts[:-1]) + " and " + parts[-1]


def written_out_seconds(seconds: float) -> str:
    """A limit given in seconds, in words: `10 seconds`, `1 second`, `0.5 seconds`.

    For a timeout, which may be a fraction of a second; a whole number goes
    through `written_out`, so `90` reads `1 minute and 30 seconds`.
    """
    if seconds == int(seconds):
        return written_out(timedelta(seconds=seconds))
    return f"{seconds:g} seconds"

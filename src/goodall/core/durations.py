"""Lengths of time written out for a person's sentences.

Called by the places that put a length of time inside a sentence: the
runner's timeout messages and the work block summary's focus rows. The
owner's rule, 2026-12-16: in sentences, write out "hours", "minutes" and
"seconds"; keep abbreviations such as `2 min 5 s` for labels, such as a
timeline row's length or a table cell. A function that builds a label keeps
its own short form, so look at where a text is shown before choosing.

The trap: the same length is often built once and shown twice, once in a
sentence and once in a label. Build each where it is shown.
"""

from datetime import timedelta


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

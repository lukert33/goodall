"""What each working session did last, read from the file it writes its output to (goodall-g6t.5).

Why this exists. A working seat used to be one line, identical from the first minute to the sixth hour,
and the owner had to `tmux attach` to each session to learn whether it was moving. The factory already
keeps each session's output as JSON lines in `<factory folder>/sessions/<session>.output.jsonl`; this
turns the end of that file into a few short steps and a sign of life.

Who calls it. `factory_watch` (the terminal view) and `factory_history` (the page and its event stream).
Both call `read_activities` every second or so, so it costs no `bd` call and reads only the end of
each file, however large the file is.

Design decisions a reader would otherwise have to reverse-engineer:

- Only the kind of step and a short summary are kept: the tool a session called and its main argument
  (a command's first line, a file's path), or the start of a message. A tool's result and a file's
  contents are never read into a step, since they can hold anything. Each summary is one line of at
  most `SUMMARY_LENGTH` characters. Nothing here is written to Beads, because the log is public.
- The time of the last output is the output file's modification time, not a time in the lines: the lines
  carry none.
- Only the last `BYTES_READ` bytes are read, so the first line may be cut in half; it is dropped.
  A single line longer than that (one big tool result) is cut too and cannot be parsed, so it
  shows as no step, which is the right outcome for a line we must not show anyway.
- A session is quiet when its file has been still for `QUIET_AFTER_SECONDS`. Its time is counted from
  the file's last write, or from when the session started when it has written nothing.
- It uses the standard library only, as every tool the Mac's own `python3` runs does.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

BYTES_READ = 256 * 1024
STEPS_KEPT = 20
SUMMARY_LENGTH = 80
QUIET_AFTER_SECONDS = 10 * 60

# How a tool's call is told in a few words: the argument that says most, by tool name.
MAIN_ARGUMENT = {
    "Bash": "command",
    "Read": "file_path",
    "Edit": "file_path",
    "Write": "file_path",
    "NotebookEdit": "notebook_path",
    "Grep": "pattern",
    "Glob": "pattern",
    "Agent": "description",
    "WebFetch": "url",
    "WebSearch": "query",
    "Skill": "skill",
}


@dataclass
class Step:
    """One thing a session did: a tool it called, a message it wrote, or its ending."""

    kind: str  # "tool", "message" or "finished"
    summary: str


@dataclass
class Activity:
    """The last steps of one session, oldest first, and when its file was last written (None: no file yet)."""

    steps: list[Step] = field(default_factory=list)
    last_output_at: float | None = None


def one_short_line(text: str) -> str:
    """The first non-empty line of `text`, with its spaces squeezed, cut to `SUMMARY_LENGTH`."""
    for line in text.splitlines():
        squeezed = " ".join(line.split())
        if squeezed:
            if len(squeezed) > SUMMARY_LENGTH:
                return squeezed[: SUMMARY_LENGTH - 1] + "…"
            return squeezed
    return ""


def tool_summary(name: str, arguments: object) -> str:
    """ "Bash: git status", from a tool call's name and its arguments. Never more than one short line."""
    main_key = MAIN_ARGUMENT.get(name)
    if main_key and isinstance(arguments, dict):
        value = arguments.get(main_key)
        if isinstance(value, str) and value.strip():
            return f"{name}: {one_short_line(value)}"
    return name


def steps_from(message: object) -> list[Step]:
    """The steps one line of the output tells of. A tool's result (a `user` line) tells of none."""
    steps: list[Step] = []
    if not isinstance(message, dict):
        return steps
    if message.get("type") == "result":
        return [Step("finished", "the session ended")]
    if message.get("type") != "assistant":
        return steps
    body = message.get("message")
    content = body.get("content") if isinstance(body, dict) else None
    if not isinstance(content, list):
        return steps
    for block in content:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "tool_use":
            steps.append(Step("tool", tool_summary(str(block.get("name") or "a tool"), block.get("input"))))
        elif block.get("type") == "text":
            text = one_short_line(str(block.get("text") or ""))
            if text:
                steps.append(Step("message", text))
    return steps


def read_the_end(output_file: Path) -> tuple[list[str], float] | None:
    """The complete lines in the last `BYTES_READ` bytes of a file, and its modification time. None: no file."""
    try:
        with output_file.open("rb") as opened:
            size = opened.seek(0, 2)
            start = max(0, size - BYTES_READ)
            opened.seek(start)
            raw = opened.read()
        modified_at = output_file.stat().st_mtime
    except OSError:
        return None
    lines = raw.decode("utf-8", errors="replace").splitlines()
    if start > 0 and lines:
        lines = lines[1:]  # the first line began before what was read
    return lines, modified_at


def read_activity(output_file: Path) -> Activity:
    """The last `STEPS_KEPT` steps in a session's output file, and when it was last written."""
    ended = read_the_end(output_file)
    if ended is None:
        return Activity()
    lines, modified_at = ended
    steps: list[Step] = []
    for line in lines:
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue  # `2>&1` can put a warning that is not JSON in the file, and a cut line is not JSON
        steps += steps_from(message)
    return Activity(steps=steps[-STEPS_KEPT:], last_output_at=modified_at)


def read_activities(sessions_folder: Path, sessions: dict[str, str]) -> dict[str, Activity]:
    """The activity of each working seat, by seat key, given the session each seat runs."""
    activities: dict[str, Activity] = {}
    for seat_key, session in sessions.items():
        if session:
            activities[seat_key] = read_activity(sessions_folder / f"{session}.output.jsonl")
    return activities


def seconds_quiet(activity: Activity, started_at_epoch: float | None, now: float) -> float | None:
    """Seconds since the session last wrote, or since it started when it has written nothing. None: unknown."""
    since = activity.last_output_at if activity.last_output_at is not None else started_at_epoch
    if since is None:
        return None
    return max(0.0, now - since)


def is_quiet(activity: Activity, started_at_epoch: float | None, now: float) -> bool:
    quiet_for = seconds_quiet(activity, started_at_epoch, now)
    return quiet_for is not None and quiet_for >= QUIET_AFTER_SECONDS


def ago(seconds: float) -> str:
    """ "under a minute", "5 minutes", "2 hours 3 minutes". It changes once a minute, so a view that redraws
    when its text differs does not redraw every second."""
    minutes = int(seconds // 60)
    if minutes < 1:
        return "under a minute"
    hours, minutes = divmod(minutes, 60)
    if hours == 0:
        return f"{minutes} minute{'s' if minutes != 1 else ''}"
    return f"{hours} hour{'s' if hours != 1 else ''} {minutes} minute{'s' if minutes != 1 else ''}"


def last_step_in_words(activity: Activity, now: float) -> str:
    """ "last: Bash: git status, under a minute ago", or a sentence saying it has written nothing yet."""
    if not activity.steps or activity.last_output_at is None:
        return "no output yet"
    return f"last: {activity.steps[-1].summary}, {ago(max(0.0, now - activity.last_output_at))} ago"


def quiet_in_words(seat_key: str, activity: Activity, started_at_epoch: float | None, now: float) -> str:
    """The sentence for the failures section when a session is quiet, or "" when it is not."""
    if not is_quiet(activity, started_at_epoch, now):
        return ""
    quiet_for = seconds_quiet(activity, started_at_epoch, now) or 0.0
    line = f"{seat_key}: quiet, no output for {ago(quiet_for)}"
    if activity.steps:
        line += f" (last step: {activity.steps[-1].summary})"
    return line

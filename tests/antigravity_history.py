"""A made-up Antigravity history, for the tests of the backfill, the report, the preview timeline and the export.

Not a test file itself: tests import `write_antigravity_conversation` and
hand it a home folder inside `tmp_path`. It writes one conversation the way
Antigravity keeps it (goodall.capture.antigravity_family), so no test ever
reads a real one:

    .gemini/<application folder>/brain/<conversation id>/.system_generated/logs/transcript_full.jsonl
    .gemini/<application folder>/brain/<conversation id>/.system_generated/logs/chunks/transcript_full/<n>.jsonl

One step per line, with the keys Antigravity writes: `step_index`,
`source`, `type`, `status`, `created_at` (UTC, whole seconds, ending in
Z), and `content` holding MADE_UP_CONTENT, so a test can check that goodall
never prints or exports it. Steps alternate between a person's input and
the model's reply. Each file's modification time is set to its last step's
time, as it would be had Antigravity written it then.
"""

import json
import os
from datetime import datetime
from pathlib import Path

# The made-up words in every step's `content`. Goodall must never print, store or export them.
MADE_UP_CONTENT = "A made-up Antigravity prompt about the example garden."

# Made-up conversation ids: lowercase UUIDs, as Antigravity names its conversations.
CONVERSATION = "7d1c3b0e-5a2f-4c6d-9e8b-1f2a3b4c5d6e"
OTHER_CONVERSATION = "c0ffee00-1234-4abc-8def-0123456789ab"


def created_at_text(moment: datetime) -> str:
    """A step's time as Antigravity writes it: UTC to the whole second, ending in Z."""
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def logs_folder(home: Path, conversation: str, application_folder_name: str = "antigravity") -> Path:
    """Where Antigravity keeps one conversation's transcripts."""
    return home / ".gemini" / application_folder_name / "brain" / conversation / ".system_generated" / "logs"


def step_lines(moments: list[datetime], first_step_index: int = 0) -> list[str]:
    """One step for each moment, alternating a person's input and the model's reply."""
    lines = []
    for place, moment in enumerate(moments):
        if place % 2 == 0:
            source, step_type = "USER_EXPLICIT", "USER_INPUT"
        else:
            source, step_type = "MODEL", "PLANNER_RESPONSE"
        step = {
            "step_index": first_step_index + place,
            "source": source,
            "type": step_type,
            "status": "DONE",
            "created_at": created_at_text(moment),
            "content": MADE_UP_CONTENT,
        }
        lines.append(json.dumps(step))
    return lines


def write_lines(path: Path, lines: list[str], last_written_at: datetime) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.utime(path, (last_written_at.timestamp(), last_written_at.timestamp()))
    return path


def write_antigravity_conversation(
    home: Path,
    moments: list[datetime],
    conversation: str = CONVERSATION,
    application_folder_name: str = "antigravity",
    in_chunks_only: bool = False,
) -> Path:
    """Write one conversation with a step at each moment, and return the file written.

    With `in_chunks_only`, the steps are written to one chunk file and no
    whole transcript, as `agy` leaves a conversation stopped mid-turn.
    """
    logs = logs_folder(home, conversation, application_folder_name)
    lines = step_lines(moments)
    if in_chunks_only:
        return write_lines(logs / "chunks" / "transcript_full" / "0.jsonl", lines, max(moments))
    return write_lines(logs / "transcript_full.jsonl", lines, max(moments))


def write_antigravity_chunks(
    home: Path,
    pieces: list[bytes],
    last_written_at: datetime,
    conversation: str = CONVERSATION,
    application_folder_name: str = "antigravity-cli",
) -> None:
    """Write a conversation as chunk files alone, one for each piece, named with eight digits in order.

    Antigravity cuts its chunks at a fixed size, so a piece may end in the
    middle of a step, or of a character.
    """
    chunks_folder = logs_folder(home, conversation, application_folder_name) / "chunks" / "transcript_full"
    chunks_folder.mkdir(parents=True, exist_ok=True)
    for number, piece in enumerate(pieces):
        chunk_file = chunks_folder / f"{number:08d}.jsonl"
        chunk_file.write_bytes(piece)
        os.utime(chunk_file, (last_written_at.timestamp(), last_written_at.timestamp()))


def step_bytes(moment: datetime) -> bytes:
    """One step as Antigravity writes it, with its content's non-ASCII characters left unescaped."""
    step = {"step_index": 0, "source": "USER_EXPLICIT", "created_at": created_at_text(moment), "content": "Café"}
    return json.dumps(step, ensure_ascii=False).encode("utf-8") + b"\n"

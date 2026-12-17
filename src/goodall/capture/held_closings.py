"""What goodall said about a work block it closed by itself while nobody was reading, held for a person.

`goodall check-time-limit`, which the menu bar icon's helper runs every
minute, closes a work block that reached its time limit or was left idle.
Nobody reads its output: the helper writes it to a log only when the
command fails. So what it would have told a person, the paragraph saying
the work block was closed and the warnings of work its timeline entries
leave out (goodall.attribution.timeline_gaps), is held here (`hold`), and
the next `goodall start`, `stop`, `pause` or `status` a person runs in a
terminal shows it once and removes it (`take`). That is the project
owner's choice of 2026-12-16 (goodall-ui7k, goodall-bb6o). `goodall
status --json` leaves it: a program reads that, and its document has no
place for the paragraph. `goodall keep-recording` neither holds nor takes:
check-time-limit has almost always closed the block a minute before.

    <log directory>/work-blocks/held-closings/<work block id>.json

One file looks like:

    {"schema_version": 1, "work_block_id": "20261116T093000Z-ada-lovelace-0a1b2c3d",
     "paragraphs": ["Your work block on research, started ..., was left running: ..."],
     "warnings": [{"kind": "application_in_front_without_agent_session", "what_happened": "...",
                   "why": "...", "what_to_do_next": ""}]}

Called by goodall.capture.work_block_commands.settle. This module is in
capture/, so it imports only the standard library and goodall.core
(AGENTS.md invariant 7), and nothing from attribution/ (invariant 8): the
warnings arrive already worked out, as `Failure`s.

Decisions a reader would otherwise reverse-engineer:

- One file per work block, written whole and then moved into place, so a
  check-time-limit that holds while a status takes never loses or mixes
  either's words: no file is ever read, changed and written back.
- A run by the menu bar icon (`GOODALL_RUN_BY=menu-bar-icon`, set by
  menu-bar-icon/main.swift) does not take them: its output is dropped, so
  taking them there would use them up unread. `run_by_menu_bar_icon` says
  which run that is. A helper built before this variable existed does not
  set it, and its runs take them until it is rebuilt.
- Taken last while settling, after the slow copies, so a command
  interrupted during them leaves the words for the next one. They are
  removed before they are printed, so a crash in between loses them; the
  notification already said the work block closed.
- A file that cannot be read is a warning, every time, and is left in place
  for a person to look at: it holds words, not records, so the work block's
  record is unaffected, and nothing is gained by deleting it unseen.
- Holding never raises. Nobody reads the command that holds, so a file
  that cannot be written loses only those words; the work block's record,
  its copies and the notification that it closed are unaffected.
- A file whose `schema_version` is newer than this goodall knows is left in
  place, unread, as a damaged one is (ADR 0028).
"""

import json
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from goodall.capture import work_blocks
from goodall.core.terminal import Failure

# Inside the log directory's work-blocks folder (goodall.capture.work_blocks).
HELD_CLOSINGS_FOLDER_NAME = "held-closings"
SCHEMA_VERSION = 1

# The environment variable the menu bar icon's helper sets on every goodall it runs, and its value.
RUN_BY_ENVIRONMENT_VARIABLE = "GOODALL_RUN_BY"
RUN_BY_MENU_BAR_ICON = "menu-bar-icon"


@dataclass(frozen=True)
class HeldClosing:
    """What goodall would have said about one work block it closed: its paragraphs, then its warnings."""

    work_block_id: str
    paragraphs: list[str]
    warnings: list[Failure]


@dataclass(frozen=True)
class TakenClosings:
    """What `take` found: each held closing, oldest work block first, and a warning for each file not read."""

    closings: list[HeldClosing] = field(default_factory=list)
    problems: list[Failure] = field(default_factory=list)


def held_closings_folder(log_directory: Path) -> Path:
    """Where held closings live in this log directory."""
    return work_blocks.WorkBlockFiles(log_directory).folder / HELD_CLOSINGS_FOLDER_NAME


def run_by_menu_bar_icon(environment: Mapping[str, str]) -> bool:
    """True when this goodall was run by the menu bar icon's helper, which reads none of its output."""
    return environment.get(RUN_BY_ENVIRONMENT_VARIABLE, "") == RUN_BY_MENU_BAR_ICON


def was_run_by_menu_bar_icon() -> bool:
    """`run_by_menu_bar_icon` for this process's own environment."""
    return run_by_menu_bar_icon(os.environ)


def hold(log_directory: Path, closing: HeldClosing) -> None:
    """Keep what goodall would have said about a work block it closed, for a person's next command. Never raises."""
    folder = held_closings_folder(log_directory)
    held_file = folder / f"{closing.work_block_id}.json"
    temporary_file = folder / f".{closing.work_block_id}.json.tmp"
    warning_documents = []
    for warning in closing.warnings:
        warning_documents.append(warning.as_json())
    document = {
        "schema_version": SCHEMA_VERSION,
        "work_block_id": closing.work_block_id,
        "paragraphs": closing.paragraphs,
        "warnings": warning_documents,
    }
    try:
        work_blocks.make_folders(work_blocks.WorkBlockFiles(log_directory))
        folder.mkdir(mode=work_blocks.FOLDER_PERMISSIONS, exist_ok=True)
        temporary_file.unlink(missing_ok=True)
        work_blocks.write_new_file(temporary_file, json.dumps(document) + "\n")
        temporary_file.replace(held_file)
    except OSError:
        return


def take(log_directory: Path) -> TakenClosings:
    """Read every held closing and remove each one read; one that cannot be read is a warning and stays."""
    folder = held_closings_folder(log_directory)
    try:
        held_files = sorted(folder.glob("*.json"))
    except OSError:
        return TakenClosings()
    closings = []
    problems = []
    for held_file in held_files:
        closing = read_held_closing(held_file)
        if closing is None:
            problems.append(held_closing_unreadable_failure(held_file))
            continue
        try:
            held_file.unlink()
        except FileNotFoundError:
            # Another goodall took it first, and shows it itself.
            continue
        except OSError:
            # Shown now and left in place: shown again next time, which is the safer side.
            pass
        closings.append(closing)
    return TakenClosings(closings=closings, problems=problems)


def read_held_closing(held_file: Path) -> HeldClosing | None:
    """One held closing, or None when the file cannot be read or is not in a shape this goodall knows."""
    try:
        document = json.loads(held_file.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    if not isinstance(document, dict) or document.get("schema_version") != SCHEMA_VERSION:
        return None
    work_block_id = document.get("work_block_id")
    paragraphs = document.get("paragraphs")
    warning_documents = document.get("warnings")
    if (
        not isinstance(work_block_id, str)
        or not isinstance(paragraphs, list)
        or not isinstance(warning_documents, list)
    ):
        return None
    for paragraph in paragraphs:
        if not isinstance(paragraph, str):
            return None
    warnings = []
    for warning_document in warning_documents:
        warning = failure_from_document(warning_document)
        if warning is None:
            return None
        warnings.append(warning)
    return HeldClosing(work_block_id=work_block_id, paragraphs=paragraphs, warnings=warnings)


def failure_from_document(document: object) -> Failure | None:
    """A warning as `Failure.as_json` wrote it, or None when it is not in that shape."""
    if not isinstance(document, dict):
        return None
    text_fields = []
    for key in ("kind", "what_happened", "why", "what_to_do_next"):
        value = document.get(key)
        if not isinstance(value, str):
            return None
        text_fields.append(value)
    commands = document.get("commands_to_try", [])
    if not isinstance(commands, list):
        return None
    for command in commands:
        if not isinstance(command, str):
            return None
    kind, what_happened, why, what_to_do_next = text_fields
    return Failure(
        kind=kind,
        what_happened=what_happened,
        why=why,
        what_to_do_next=what_to_do_next,
        commands_to_try=tuple(commands),
    )


def held_closing_unreadable_failure(held_file: Path) -> Failure:
    """The warning for a held closing goodall cannot read."""
    return Failure(
        kind="held_closing_unreadable",
        what_happened=("Goodall closed a work block by itself, and could not read what it kept to tell you about it."),
        why=f"The file {held_file} is damaged, or was written by a newer goodall. The work block's record is not "
        "affected.",
        what_to_do_next=(
            "Run goodall timeline to see that work block and its warnings, then delete the file so this warning stops."
        ),
    )

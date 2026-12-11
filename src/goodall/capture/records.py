"""Goodall's own records: work blocks, notes, mistakes, agent briefings, work block fixes, deletions and teardowns.

This module defines the seven kinds of record that goodall and contributors
write into an eval's record repo, and turns each between a Python value and
the text of its file. The commands that write records (`goodall annotate`, `goodall mistake`,
`goodall briefing`, the work-block commands `goodall start` and `goodall stop`, `goodall
fixblock`, `goodall delete` and `goodall teardown`) and the export to
Inspect call it. It reads and writes no files and runs no programs: every
function here takes values or text and returns values or text, so it is
easy to test and safe to call anywhere.

The schemas are described for people in docs/capture/record-schemas.md, and every
shape here is PROVISIONAL: each record carries `schema_version` so a later
goodall can tell old files from new ones.

Design decisions a reader would otherwise have to reverse-engineer:

- One file per record, so two contributors never edit the same file. A
  file's name is its record id: a UTC timestamp, the contributor id and a
  random suffix (see `make_record_id`).
- Records are never rewritten (ADR 0003), with one exception the project
  owner decided (ADR 0021): when a person deletes what a work block
  captured (`goodall delete`, goodall.capture.work_block_deletion), its record is
  replaced by a deleted work block, which keeps only its id, who asked and
  when. Git history is left alone, so the deletion itself stays visible.
- A marked mistake is the other exception (ADR 0039): it is the person's
  account of a mistake, which they may change as they learn more, so its
  file is rewritten and each save committed (goodall.capture.mistake_command).
  Git keeps every version, and the first commit always holds the moment it
  was marked and the first words.
- A work block record that needs
  a value corrected, such as the workstream `unknown` that goodall records
  when it cannot tell, gets a work block fix: a new small record that names
  the work block and gives the corrected value (ADR 0014). Analysis asks
  `effective_workstreams` which workstream each work block counts towards.
- An agent briefing records a file goodall wrote for a person to give
  their agents (goodall.capture.briefing_command). Its body is the exact
  text of that file, kept byte for byte, because the mistakes it quotes may
  change afterwards (ADR 0039): it is parsed with `exact_body`, not with
  the tidying every other Markdown record gets.
- Work block records, work block fixes, deleted work blocks and teardowns
  are data, so they are JSON. Notes, marked mistakes and agent briefings
  are prose, so they are Markdown with a metadata header. The header is TOML between two
  `+++` lines: the standard
  library can read TOML (`tomllib`), the project already uses TOML for its
  settings, and YAML would need a third-party package. The standard library
  cannot write TOML, so this module has a writer of its own that covers only
  the value types records use (whole numbers, strings, lists of strings and
  UTC timestamps), and the arrays of tables a marked mistake's event
  addresses and an agent briefing's quoted mistakes are written as.
- Journal entries and interventions, which contributors wrote before notes
  replaced them (ADR 0029), are still read, as notes (`parse_note`), and
  never written or rewritten (ADR 0028). Only their step functions know
  their shapes.
- Bad input never raises. Parsing returns the record (when one could be
  built) together with a list of problems; validating returns a list of
  problems. Each problem says what to fix. Rendering is the exception: it
  raises `ValueError` if asked to render a record that fails validation,
  because that is a bug in the calling code, and an invalid file must never
  reach the record repo.
- Standard library only, so the module is safe to use from hook code
  (ADR 0005).
"""

import json
import re
import secrets
import tomllib
from collections.abc import Collection, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import PurePosixPath
from typing import Any

from goodall.core.eval_config import UNKNOWN_WORKSTREAM as UNKNOWN_WORKSTREAM
from goodall.core.local_settings import ACCOUNT_MODES, LONGEST_TIME_LIMIT_MINUTES
from goodall.core.quoting import key_format_in

# The version of the schemas in this file, which goodall writes. A file with
# a higher number was written by a newer goodall and is refused; one with
# version 1 is read and upgraded in memory (`upgrade_to_current_schema`),
# never rewritten. Version 2 renamed every reference to another record to
# end in `_id` or `_ids`. Version 3 added the work block end state
# `timed_out` and the time limit's fields (goodall-fs9.30): every other
# shape is as in version 2, but a version 2 goodall would refuse such a work
# block record as invalid, so the version was raised to make it say
# "upgrade goodall" instead. One number covers every kind of record here.
SCHEMA_VERSION = 3

# The value of `record_type` in each kind of file. It makes a file
# self-describing even when it is moved out of its folder.
WORK_BLOCK_RECORD_TYPE = "work_block"
NOTE_RECORD_TYPE = "note"
WORK_BLOCK_FIX_RECORD_TYPE = "work_block_fix"
DELETED_WORK_BLOCK_RECORD_TYPE = "deleted_work_block"
TEARDOWN_RECORD_TYPE = "teardown"
MISTAKE_RECORD_TYPE = "mistake"
AGENT_BRIEFING_RECORD_TYPE = "agent_briefing"

# The `record_type` of the two kinds of file a note was written as before
# notes replaced them (ADR 0029). Goodall reads them as notes, never writes them.
JOURNAL_ENTRY_RECORD_TYPE = "journal_entry"
INTERVENTION_RECORD_TYPE = "intervention"

# The folder, inside the record repo, that holds each kind of record.
WORK_BLOCKS_FOLDER = "work-blocks"
NOTES_FOLDER = "notes"
JOURNAL_FOLDER = "journal"
INTERVENTIONS_FOLDER = "interventions"
WORK_BLOCK_FIXES_FOLDER = "work-block-fixes"
TEARDOWNS_FOLDER = "teardowns"
MISTAKES_FOLDER = "mistakes"
AGENT_BRIEFINGS_FOLDER = "agent-briefings"

# Everything `goodall teardown` can remove, in the order it removes them:
# each a file or folder goodall installed or added (goodall.setup.teardown says
# where each one is). A teardown record names only these, so it can never
# say it removed a record.
TEARDOWN_ITEMS = (
    "activitywatch_agent",
    "claude_code_hooks",
    "antigravity_hooks",
    "first_sign_in_marker",
    "env_file",
    "local_settings",
    "first_run_agent",
    "menu_bar_icon_agent",
    "paths_entry",
    "staged_answers",
    "first_run_script",
    "staging_folder",
    "installed_goodall",
    "menu_bar_icon_application",
)

# The steps of winding an eval down that are the person's own, which
# `goodall teardown --account-steps` takes the person through on a page
# (goodall.surfaces.teardown_steps_page), and how each can end: the person
# confirmed they did it, skipped it, or goodall has nothing to offer for it
# yet (the final export). A teardown record names only these.
ACCOUNT_STEP_IDS = ("final_export", "revoke_secrets", "close_paid_accounts", "delete_eval_account")
ACCOUNT_STEP_OUTCOMES = ("confirmed", "skipped", "not_built")

# Every folder that holds notes. New notes go in `notes/`; the other two
# hold journal entries and interventions written before notes replaced them
# (ADR 0029), which `parse_note` reads as notes and nothing rewrites.
NOTE_FOLDERS = (NOTES_FOLDER, JOURNAL_FOLDER, INTERVENTIONS_FOLDER)

# The line that opens and closes the metadata header of a Markdown record.
# `+++` is the usual marker for a TOML header (`---` usually means YAML).
HEADER_FENCE = "+++"

# How a work block ended. "inferred" means nobody closed it and its end was
# taken from its last heartbeat (the glossary's "inferred end"). "timed_out"
# means goodall ended it at its time limit (goodall-fs9.30, ADR 0021): the
# record then carries `time_limit_minutes`, and the end is its deadline.
END_STATES = ("clean", "abnormal", "inferred", "timed_out")
TIMED_OUT_END_STATE = "timed_out"

# Whether a work block's telemetry was captured (PROVISIONAL, the owner's to
# confirm): `captured` means requests were stored and goodall never found its
# receiver down; `incomplete` that requests were stored but the receiver was
# down for part of the work block; `missing` that no request was stored at
# all. A record without the field says nothing either way, because it was
# written before goodall captured telemetry, or goodall never tried to.
TELEMETRY_STATES = ("captured", "incomplete", "missing")

# What a marked mistake says it was, each value as GLOSSARY.md defines it
# (ADR 0039). Every one starts as UNKNOWN when the mistake is marked, and the
# person sets it later, at a retrospective. Impact is the person's judgment
# of their own work, not an oversight score; where it was caught keeps its
# two values (ADR 0018).
UNKNOWN = "unknown"
IMPACTS = ("quick_fix", "costly_fix", "project_damage", "harm_beyond_the_project", UNKNOWN)
MADE_BY = ("agent", "human", "hybrid", UNKNOWN)
CAUGHT = ("at_review", "downstream", UNKNOWN)

# The line that divides a marked mistake's prose from its postmortem
# summary. Everything after the first line that holds exactly this is the
# summary, so the prose itself may never hold the line (`_Checker.mistake_text`).
POSTMORTEM_HEADING = "## Postmortem summary"

# UNKNOWN_WORKSTREAM, the workstream recorded when goodall cannot tell which
# one a work block was for, is defined in core/eval_config.py, where the config
# reader refuses it as a name; it is re-exported here under its old name.


@dataclass(frozen=True)
class RecordProblem:
    """One thing wrong with a record or its file, and what to do about it.

    `field` names the field at fault, or is empty when the problem is with the
    file as a whole. `message` is a full sentence that ends by saying what to
    change. A message never repeats a value that might be secret.
    """

    field: str
    message: str


@dataclass(frozen=True)
class Note:
    """A contributor's own prose about the work, associated with one moment on the timeline (ADR 0029).

    `occurred_at` is the moment the note is about: when the person began
    writing it, unless they backdated it. It is never later than
    `written_at`, when it was written. `work_block_id` is the work block
    that was active at `occurred_at`, or None when there was none.

    The last two fields are empty for every note goodall writes. They are
    set only on a note read from a file written before notes existed
    (`parse_note`): `upgraded_from` is that file's `record_type`
    (`journal_entry` or `intervention`), and `kept_fields` holds the
    intervention's own fields, such as its `category` and `decision`, by
    name, so a reader can still find them. Such a note is never written
    back out: the older file stays as it was (ADR 0028).
    """

    schema_version: int
    id: str
    contributor_id: str
    occurred_at: datetime
    written_at: datetime
    work_block_id: str | None
    body: str
    upgraded_from: str | None = None
    kept_fields: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class MistakeOrigin:
    """One event in the record a marked mistake was made at, by its event address (ADR 0026).

    The same five parts every analysis layer points with, read from the
    verbatim raw record, so it survives a rebuild of the timeline. An event
    with no timeline entry is addressed by `kept_in` and `path` alone, so
    the other three may be None.
    """

    kept_in: str
    path: str
    position: int | None = None
    content_block: int | None = None
    kind: str | None = None


@dataclass(frozen=True)
class Mistake:
    """A mistake a person marked, which they may change later (ADR 0039).

    `marked_at` is when it was marked and `work_block_id` the work block
    active then, or None after one. `text` is the person's prose about it.
    `impact`, `made_by` and `caught` take one value each from IMPACTS,
    MADE_BY and CAUGHT, and start as UNKNOWN. `mistake_origin` holds the
    events it was made at; empty means untraced, and goodall never guesses
    one. `postmortem_summary` is the person's account of why, or None.
    """

    schema_version: int
    id: str
    contributor_id: str
    marked_at: datetime
    work_block_id: str | None
    impact: str
    made_by: str
    caught: str
    mistake_origin: tuple[MistakeOrigin, ...]
    text: str
    postmortem_summary: str | None


@dataclass(frozen=True)
class MachineFacts:
    """What goodall observed about the machine a work block ran on.

    Observed when the work block starts, never configured (ADR 0009).
    `macos_version` is None on any other system (goodall's own tests run on
    Linux); `claude_code_version` is None when Claude Code was not found.
    """

    hostname: str
    macos_version: str | None
    goodall_version: str
    claude_code_version: str | None


@dataclass(frozen=True)
class WorkBlockRecord:
    """A logged stretch of one contributor's work on one workstream.

    `ended_at` and `end_state` are both None while the work block is still
    running, and both set once it has ended. `claude_session_ids` holds the
    Claude Code session ids of the Claude sessions that fell inside it. It is
    a tuple, not a list, so a record cannot be changed after it is built.
    `telemetry` is one of TELEMETRY_STATES once the work block has ended, or
    None when goodall does not say (while running, and in records written
    before goodall captured telemetry). `account_mode` is the account mode
    local settings named when the work block started, one of
    goodall.core.local_settings.ACCOUNT_MODES (ADR 0021): an observation, like the
    machine facts, so an analyst can tell a work block recorded in an eval
    account from one recorded in an account also used for other things. It
    is None only in records written before account modes existed.
    `continues_work_block_id` is the id of the work block this one continues:
    the one that was paused when this one started (`goodall pause`,
    ADR 0021). None for a work block that continues none, which is most of
    them. `antigravity_conversation_ids` holds the ids of the Antigravity
    conversations whose hooks left a heartbeat in it (goodall.capture.antigravity_hook),
    empty when there were none. `codex_thread_ids` holds the ids of the Codex
    threads that had a record inside the work block when it ended, the very
    threads its copy takes (goodall.capture.agent_session_copies), sorted,
    and empty when there were none. Codex tells goodall nothing while a work
    block runs, so they are looked for when it ends, not heard as it runs.

    `time_limit_minutes` is the time limit the work block started with, from
    local settings (ADR 0021), or None when it had none. It is set at the
    start, so changing the setting changes only later work blocks.
    `time_limit_extended_at` holds the moments the person chose to keep
    recording, each adding the limit again (goodall.capture.work_blocks says
    how the deadline is counted); it is filled in only when the record ends,
    because the running record (the marker) is never rewritten.
    `time_limit_lifted_at` is the moment the person chose to keep recording
    until they stopped it, which removed the deadline for this work block
    only; None when they did not. Filled in the same way.
    """

    schema_version: int
    id: str
    contributor_id: str
    workstream: str
    started_at: datetime
    ended_at: datetime | None
    end_state: str | None
    machine: MachineFacts
    claude_session_ids: tuple[str, ...]
    telemetry: str | None = None
    account_mode: str | None = None
    continues_work_block_id: str | None = None
    antigravity_conversation_ids: tuple[str, ...] = ()
    time_limit_minutes: int | None = None
    time_limit_extended_at: tuple[datetime, ...] = ()
    codex_thread_ids: tuple[str, ...] = ()
    time_limit_lifted_at: datetime | None = None


@dataclass(frozen=True)
class WorkBlockFix:
    """A corrected value for one work block, recorded beside its record, which is never changed.

    `work_block_id` is the id of the work block it fixes. Each value it can
    correct is an optional field named as in the work block record, None
    when this fix leaves that value alone; at least one is set. Today the
    only one is `workstream`; another value would be another optional field,
    so the shape never changes. When a work block has several fixes, the one
    written last wins (`effective_workstreams`).
    """

    schema_version: int
    id: str
    contributor_id: str
    written_at: datetime
    work_block_id: str
    workstream: str | None


@dataclass(frozen=True)
class DeletedWorkBlock:
    """What is left of a work block whose captured data a person deleted: that it was, and when.

    It takes the work block record's place, at the same file name and with
    the same `id`, so notes and fixes that name the
    work block still name something, and so does a later work block that
    names it in `continues_work_block_id`. Everything else the record held
    (its times, workstream, machine facts, Claude sessions, account mode and
    the work block it continued) is dropped, because a person asked for the
    work block to be forgotten. `contributor_id` is who asked.
    `other_work_block_ids_that_lost_transcripts` names the other work blocks
    that lost a transcript with it: a transcript is deleted whole, and one
    agent session can have records inside several work blocks.
    """

    schema_version: int
    id: str
    contributor_id: str
    deleted_at: datetime
    other_work_block_ids_that_lost_transcripts: tuple[str, ...]


@dataclass(frozen=True)
class AccountStep:
    """How one account step ended: `step` is from ACCOUNT_STEP_IDS, `outcome` from ACCOUNT_STEP_OUTCOMES."""

    step: str
    outcome: str


@dataclass(frozen=True)
class Teardown:
    """What `goodall teardown` removed from one macOS user account, and from the Mac, and when.

    `contributor_id` is the contributor whose account it ran in. `removed`
    names, from TEARDOWN_ITEMS, what this run removed, in the order it
    removed them. `left_in_place` names what it found and did not remove:
    the administrator install's files, from an account that is not an
    administrator, and goodall itself and the menu bar icon, unless the
    administrator asked. Neither ever names the record repo or the log
    directory, which teardown never touches. It holds no path, because a
    path names the account, and records are meant to be published.

    `account_steps` says how each step that is the person's own ended, when
    the run took them through those steps; it is empty when it did not, and
    in a file written before it existed, which is read as empty (a new key
    that only adds, so the schema version stays 2).
    """

    schema_version: int
    id: str
    contributor_id: str
    removed_at: datetime
    removed: tuple[str, ...]
    left_in_place: tuple[str, ...]
    account_steps: tuple[AccountStep, ...] = ()


@dataclass(frozen=True)
class QuotedMistake:
    """One marked mistake an agent briefing quotes: its id, and the commit that saved the version quoted."""

    mistake_id: str
    version: str


@dataclass(frozen=True)
class AgentBriefing:
    """A file goodall wrote for a person to give their agents, and exactly what it said.

    `written_to` is the full path of the file, as goodall wrote it.
    `work_block_ids` are the work blocks whose marked mistakes it quotes, in
    order; a mistake marked outside any work block adds none.
    `quoted_mistakes` names each mistake quoted, in the order it was quoted,
    with the version quoted, since a mistake may change afterwards. `text`
    is the file's text, byte for byte.
    """

    schema_version: int
    id: str
    contributor_id: str
    written_at: datetime
    written_to: str
    work_block_ids: tuple[str, ...]
    quoted_mistakes: tuple[QuotedMistake, ...]
    text: str


# Any one of goodall's own records.
Record = WorkBlockRecord | Note | Mistake | AgentBriefing | WorkBlockFix | DeletedWorkBlock | Teardown


@dataclass(frozen=True)
class ParseResult[RecordType]:
    """What parsing a file's text produced.

    `record` is None when the text was too broken to build a record from;
    `problems` then says why. A record can also come back together with
    problems that did not stop it being built, such as an unknown key.
    """

    record: RecordType | None
    problems: list[RecordProblem]


# ---------------------------------------------------------------------------
# Record ids and file names
# ---------------------------------------------------------------------------


def make_record_id(moment: datetime, contributor: str, suffix: str | None = None) -> str:
    """Make the id, and so the file name, of a new record.

    The id looks like `20261116T093000Z-ada-lovelace-7f3a9c2e`:

    - the UTC time first, in a fixed-width form, so a folder listing sorts
      records in time order;
    - the contributor id next, so two contributors writing in the same second
      can never produce the same name;
    - eight random hexadecimal characters last, so the same contributor
      writing twice in one second (two terminals, two agents) cannot collide.

    The time has no colons, because macOS Finder shows a colon in a file name
    as a slash. Every character is lowercase apart from the fixed `T` and `Z`,
    so names cannot clash on a case-insensitive disk.

    Pass `suffix` only in tests, to make the id predictable.
    """
    if suffix is None:
        suffix = secrets.token_hex(4)
    timestamp = _as_utc(moment).strftime("%Y%m%dT%H%M%SZ")
    return f"{timestamp}-{contributor}-{suffix}"


# ---------------------------------------------------------------------------
# Building records
# ---------------------------------------------------------------------------


def build_note(
    contributor_id: str,
    occurred_at: datetime,
    written_at: datetime,
    body: str,
    work_block_id: str | None = None,
    suffix: str | None = None,
) -> Note:
    """Build a new note, giving it an id from the moment it is about.

    The id uses `occurred_at`, not `written_at`, so a note written about an
    earlier moment still sorts where that moment was.
    """
    occurred_at = _as_utc(occurred_at)
    return Note(
        schema_version=SCHEMA_VERSION,
        id=make_record_id(occurred_at, contributor_id, suffix),
        contributor_id=contributor_id,
        occurred_at=occurred_at,
        written_at=_as_utc(written_at),
        work_block_id=work_block_id,
        body=_tidy_body(body),
    )


def build_mistake(
    contributor_id: str,
    marked_at: datetime,
    text: str,
    work_block_id: str | None = None,
    suffix: str | None = None,
) -> Mistake:
    """Build a newly marked mistake: the person's first words, and every judgment unknown.

    The id uses `marked_at`, so a folder of mistakes sorts in the order they
    were marked.
    """
    marked_at = _as_utc(marked_at)
    return Mistake(
        schema_version=SCHEMA_VERSION,
        id=make_record_id(marked_at, contributor_id, suffix),
        contributor_id=contributor_id,
        marked_at=marked_at,
        work_block_id=work_block_id,
        impact=UNKNOWN,
        made_by=UNKNOWN,
        caught=UNKNOWN,
        mistake_origin=(),
        text=_tidy_body(text),
        postmortem_summary=None,
    )


def build_agent_briefing(
    briefing_id: str,
    contributor_id: str,
    written_at: datetime,
    written_to: str,
    work_block_ids: Iterable[str],
    quoted_mistakes: Iterable[QuotedMistake],
    text: str,
) -> AgentBriefing:
    """Build the record of an agent briefing, keeping `text` exactly as it was written.

    The id is made by the caller (`make_record_id`) before the text, because
    the text names it, so the person can find the record from the file.
    """
    return AgentBriefing(
        schema_version=SCHEMA_VERSION,
        id=briefing_id,
        contributor_id=contributor_id,
        written_at=_as_utc(written_at),
        written_to=written_to,
        work_block_ids=tuple(work_block_ids),
        quoted_mistakes=tuple(quoted_mistakes),
        text=text,
    )


def build_work_block_record(
    contributor_id: str,
    workstream: str,
    started_at: datetime,
    machine: MachineFacts,
    ended_at: datetime | None = None,
    end_state: str | None = None,
    claude_session_ids: Collection[str] = (),
    suffix: str | None = None,
    telemetry: str | None = None,
    account_mode: str | None = None,
    continues_work_block_id: str | None = None,
    antigravity_conversation_ids: Collection[str] = (),
    time_limit_minutes: int | None = None,
    codex_thread_ids: Collection[str] = (),
) -> WorkBlockRecord:
    """Build a work block record, giving it an id from the time it started.

    Leave `ended_at` and `end_state` out for a work block that is still
    running. `continues_work_block_id` is the id of the paused work block this
    one continues, when it continues one. `time_limit_minutes` is the time
    limit it starts with, when it has one.
    """
    started_at = _as_utc(started_at)
    if ended_at is not None:
        ended_at = _as_utc(ended_at)
    return WorkBlockRecord(
        schema_version=SCHEMA_VERSION,
        id=make_record_id(started_at, contributor_id, suffix),
        contributor_id=contributor_id,
        workstream=workstream,
        started_at=started_at,
        ended_at=ended_at,
        end_state=end_state,
        machine=machine,
        claude_session_ids=tuple(claude_session_ids),
        telemetry=telemetry,
        account_mode=account_mode,
        continues_work_block_id=continues_work_block_id,
        antigravity_conversation_ids=tuple(antigravity_conversation_ids),
        time_limit_minutes=time_limit_minutes,
        codex_thread_ids=tuple(codex_thread_ids),
    )


def build_work_block_fix(
    contributor_id: str,
    written_at: datetime,
    work_block_id: str,
    workstream: str | None = None,
    suffix: str | None = None,
) -> WorkBlockFix:
    """Build a new work block fix, giving it an id from the time it was written.

    The id uses `written_at`, not the work block's start, so fixes sort in
    the order they were made, which is the order in which they take effect.
    """
    written_at = _as_utc(written_at)
    return WorkBlockFix(
        schema_version=SCHEMA_VERSION,
        id=make_record_id(written_at, contributor_id, suffix),
        contributor_id=contributor_id,
        written_at=written_at,
        work_block_id=work_block_id,
        workstream=workstream,
    )


def build_deleted_work_block(
    work_block_id: str,
    contributor_id: str,
    deleted_at: datetime,
    other_work_block_ids_that_lost_transcripts: Collection[str],
) -> DeletedWorkBlock:
    """Build the record that replaces a deleted work block's: its id is the work block's own."""
    return DeletedWorkBlock(
        schema_version=SCHEMA_VERSION,
        id=work_block_id,
        contributor_id=contributor_id,
        deleted_at=_as_utc(deleted_at),
        other_work_block_ids_that_lost_transcripts=tuple(other_work_block_ids_that_lost_transcripts),
    )


def build_teardown(
    contributor_id: str,
    removed_at: datetime,
    removed: Collection[str],
    left_in_place: Collection[str],
    account_steps: Collection[AccountStep] = (),
    suffix: str | None = None,
) -> Teardown:
    """Build the record of one teardown, giving it an id from the time it ran."""
    removed_at = _as_utc(removed_at)
    return Teardown(
        schema_version=SCHEMA_VERSION,
        id=make_record_id(removed_at, contributor_id, suffix),
        contributor_id=contributor_id,
        removed_at=removed_at,
        removed=tuple(removed),
        left_in_place=tuple(left_in_place),
        account_steps=tuple(account_steps),
    )


# ---------------------------------------------------------------------------
# Rendering records to the text of their files
# ---------------------------------------------------------------------------


def relative_path_for(record: Record) -> PurePosixPath:
    """Return where `record`'s file goes, relative to the record repo's top folder.

    For example `notes/20261116T093000Z-ada-lovelace-7f3a9c2e.md`. The
    path uses forward slashes whatever the machine, because it names a place
    inside a git repository.
    """
    if isinstance(record, WorkBlockRecord | DeletedWorkBlock):
        return PurePosixPath(WORK_BLOCKS_FOLDER) / f"{record.id}.json"
    if isinstance(record, Note):
        return PurePosixPath(NOTES_FOLDER) / f"{record.id}.md"
    if isinstance(record, Mistake):
        return PurePosixPath(MISTAKES_FOLDER) / f"{record.id}.md"
    if isinstance(record, AgentBriefing):
        return PurePosixPath(AGENT_BRIEFINGS_FOLDER) / f"{record.id}.md"
    if isinstance(record, Teardown):
        return PurePosixPath(TEARDOWNS_FOLDER) / f"{record.id}.json"
    return PurePosixPath(WORK_BLOCK_FIXES_FOLDER) / f"{record.id}.json"


def render_record(record: Record) -> str:
    """Return the full text of the file that holds `record`.

    Raises ValueError if the record fails validation, listing every problem.
    This is the one place bad input raises: a record reaching here was built
    by goodall's own code, so an invalid one is a bug, and writing it would
    put a broken or unpublishable file into the record repo. The check uses
    no eval config, so only rules that hold for every eval are applied;
    callers check the roster, workstreams and categories with
    `validate_record` before they get here.
    """
    if isinstance(record, Note) and record.upgraded_from is not None:
        raise ValueError(
            f"a note read from a {record.upgraded_from} file is never written out: the older file is kept as it was"
        )
    problems = validate_record(record)
    if problems:
        messages = []
        for problem in problems:
            messages.append(problem.message)
        raise ValueError("cannot render an invalid record: " + " ".join(messages))
    return _render_without_checks(record)


def _render_without_checks(record: Record) -> str:
    """Render a record that has already been validated."""
    if isinstance(record, WorkBlockRecord):
        return _render_work_block_record(record)
    if isinstance(record, WorkBlockFix):
        return _render_work_block_fix(record)
    if isinstance(record, DeletedWorkBlock):
        return _render_deleted_work_block(record)
    if isinstance(record, Teardown):
        return _render_teardown(record)
    if isinstance(record, Mistake):
        return _render_mistake(record)
    if isinstance(record, AgentBriefing):
        return _render_agent_briefing(record)
    note_header: list[tuple[str, object]] = [
        ("schema_version", record.schema_version),
        ("record_type", NOTE_RECORD_TYPE),
        ("id", record.id),
        ("contributor_id", record.contributor_id),
        ("occurred_at", record.occurred_at),
        ("written_at", record.written_at),
        ("work_block_id", record.work_block_id),
    ]
    return _render_markdown_record(note_header, record.body)


def _render_work_block_record(record: WorkBlockRecord) -> str:
    """Write a work block record as indented JSON, one field per line.

    Unlike TOML, JSON has null, so an empty optional field is written as null
    rather than left out: a reader sees every field the schema has. The
    exceptions are `telemetry`, `account_mode`, `continues_work_block_id`,
    `antigravity_conversation_ids`, `time_limit_minutes`,
    `time_limit_extended_at`, `time_limit_lifted_at` and `codex_thread_ids`, added after records were
    already being written: each is left out when it has nothing to say (a
    list when it is empty), so a record without it looks exactly as before.
    The first four did not need `schema_version` raised; the time limit's
    end state `timed_out` did (version 3). `codex_thread_ids`, added at
    version 3, did not need it raised either: a reader that does not know it
    finds it only where there is a Codex thread to name.
    """
    ended_at = None
    if record.ended_at is not None:
        ended_at = _format_timestamp(record.ended_at)
    values = {
        "schema_version": record.schema_version,
        "record_type": WORK_BLOCK_RECORD_TYPE,
        "id": record.id,
        "contributor_id": record.contributor_id,
        "workstream": record.workstream,
        "started_at": _format_timestamp(record.started_at),
        "ended_at": ended_at,
        "end_state": record.end_state,
        "machine": {
            "hostname": record.machine.hostname,
            "macos_version": record.machine.macos_version,
            "goodall_version": record.machine.goodall_version,
            "claude_code_version": record.machine.claude_code_version,
        },
        "claude_session_ids": list(record.claude_session_ids),
    }
    if record.telemetry is not None:
        values["telemetry"] = record.telemetry
    if record.account_mode is not None:
        values["account_mode"] = record.account_mode
    if record.continues_work_block_id is not None:
        values["continues_work_block_id"] = record.continues_work_block_id
    if record.antigravity_conversation_ids:
        values["antigravity_conversation_ids"] = list(record.antigravity_conversation_ids)
    if record.time_limit_minutes is not None:
        values["time_limit_minutes"] = record.time_limit_minutes
    if record.time_limit_extended_at:
        extended_at = []
        for moment in record.time_limit_extended_at:
            extended_at.append(_format_timestamp(moment))
        values["time_limit_extended_at"] = extended_at
    if record.time_limit_lifted_at is not None:
        values["time_limit_lifted_at"] = _format_timestamp(record.time_limit_lifted_at)
    if record.codex_thread_ids:
        values["codex_thread_ids"] = list(record.codex_thread_ids)
    return json.dumps(values, indent=2, ensure_ascii=False) + "\n"


def _render_work_block_fix(record: WorkBlockFix) -> str:
    """Write a work block fix as indented JSON; a value the fix leaves alone is null."""
    values = {
        "schema_version": record.schema_version,
        "record_type": WORK_BLOCK_FIX_RECORD_TYPE,
        "id": record.id,
        "contributor_id": record.contributor_id,
        "written_at": _format_timestamp(record.written_at),
        "work_block_id": record.work_block_id,
        "workstream": record.workstream,
    }
    return json.dumps(values, indent=2, ensure_ascii=False) + "\n"


def _render_deleted_work_block(record: DeletedWorkBlock) -> str:
    """Write a deleted work block as indented JSON."""
    values = {
        "schema_version": record.schema_version,
        "record_type": DELETED_WORK_BLOCK_RECORD_TYPE,
        "id": record.id,
        "contributor_id": record.contributor_id,
        "deleted_at": _format_timestamp(record.deleted_at),
        "other_work_block_ids_that_lost_transcripts": list(record.other_work_block_ids_that_lost_transcripts),
    }
    return json.dumps(values, indent=2, ensure_ascii=False) + "\n"


def _render_teardown(record: Teardown) -> str:
    """Write a teardown as indented JSON."""
    values = {
        "schema_version": record.schema_version,
        "record_type": TEARDOWN_RECORD_TYPE,
        "id": record.id,
        "contributor_id": record.contributor_id,
        "removed_at": _format_timestamp(record.removed_at),
        "removed": list(record.removed),
        "left_in_place": list(record.left_in_place),
        "account_steps": [{"step": step.step, "outcome": step.outcome} for step in record.account_steps],
    }
    return json.dumps(values, indent=2, ensure_ascii=False) + "\n"


def _render_mistake(record: Mistake) -> str:
    """Write a marked mistake: its header, each event of its mistake origin as a table, then its prose.

    The origin's tables come last in the header because in TOML every key
    after a `[[mistake_origin]]` line belongs to that table. The postmortem
    summary, when there is one, follows the prose under POSTMORTEM_HEADING,
    so the file reads as the person wrote it.
    """
    header_values: list[tuple[str, object]] = [
        ("schema_version", record.schema_version),
        ("record_type", MISTAKE_RECORD_TYPE),
        ("id", record.id),
        ("contributor_id", record.contributor_id),
        ("marked_at", record.marked_at),
        ("work_block_id", record.work_block_id),
        ("impact", record.impact),
        ("made_by", record.made_by),
        ("caught", record.caught),
    ]
    header_lines = [HEADER_FENCE]
    for key, value in header_values:
        if value is None:
            continue
        header_lines.append(f"{key} = {_toml_value(value)}")
    for origin in record.mistake_origin:
        origin_values: list[tuple[str, object]] = [
            ("kept_in", origin.kept_in),
            ("path", origin.path),
            ("position", origin.position),
            ("content_block", origin.content_block),
            ("kind", origin.kind),
        ]
        header_lines.append("")
        header_lines.append("[[mistake_origin]]")
        for key, value in origin_values:
            if value is None:
                continue
            header_lines.append(f"{key} = {_toml_value(value)}")
    header_lines.append(HEADER_FENCE)
    body = record.text
    if record.postmortem_summary is not None:
        body = f"{body}\n\n{POSTMORTEM_HEADING}\n\n{record.postmortem_summary}"
    return "\n".join(header_lines) + "\n\n" + body + "\n"


def _render_agent_briefing(record: AgentBriefing) -> str:
    """Write an agent briefing: its header, a table for each quoted mistake, then the briefing's text exactly.

    The tables come last in the header, as a mistake's origin does, because
    in TOML every key after a `[[quoted_mistake]]` line belongs to that
    table. Unlike every other Markdown record, nothing is added after the
    text, not even a final newline: the body is the file goodall wrote,
    byte for byte, and `exact_body` reads it back so.
    """
    header_values: list[tuple[str, object]] = [
        ("schema_version", record.schema_version),
        ("record_type", AGENT_BRIEFING_RECORD_TYPE),
        ("id", record.id),
        ("contributor_id", record.contributor_id),
        ("written_at", record.written_at),
        ("written_to", record.written_to),
        ("work_block_ids", list(record.work_block_ids)),
    ]
    header_lines = [HEADER_FENCE]
    for key, value in header_values:
        header_lines.append(f"{key} = {_toml_value(value)}")
    for quoted in record.quoted_mistakes:
        header_lines.append("")
        header_lines.append("[[quoted_mistake]]")
        header_lines.append(f"mistake_id = {_toml_value(quoted.mistake_id)}")
        header_lines.append(f"version = {_toml_value(quoted.version)}")
    header_lines.append(HEADER_FENCE)
    return "\n".join(header_lines) + "\n\n" + record.text


def _render_markdown_record(header_values: list[tuple[str, object]], body: str) -> str:
    """Join a TOML header and a Markdown body into the text of one file."""
    header_lines = [HEADER_FENCE]
    for key, value in header_values:
        # TOML has no "null": an optional field with no value is left out.
        if value is None:
            continue
        header_lines.append(f"{key} = {_toml_value(value)}")
    header_lines.append(HEADER_FENCE)
    return "\n".join(header_lines) + "\n\n" + body + "\n"


def _toml_value(value: object) -> str:
    """Write one value in TOML. Covers only the types records use.

    Strings are written as TOML basic strings using JSON's escaping, which
    TOML accepts (\\" \\\\ \\n \\t \\uXXXX and so on). The trap: JSON leaves the
    DEL character (U+007F) unescaped and TOML forbids it raw, so it is escaped
    by hand.
    """
    # bool is a kind of int in Python; records have no booleans, so refuse it
    # rather than write `True`, which is not TOML.
    if isinstance(value, bool):
        raise TypeError("records have no true/false fields")
    if isinstance(value, int):
        return str(value)
    if isinstance(value, datetime):
        return _format_timestamp(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False).replace("\x7f", "\\u007f")
    if isinstance(value, list):
        items = []
        for item in value:
            if not isinstance(item, str):
                raise TypeError("records' lists hold only text")
            items.append(_toml_value(item))
        return "[" + ", ".join(items) + "]"
    raise TypeError(f"no TOML form for {type(value).__name__}")


# ---------------------------------------------------------------------------
# Parsing the text of a file back into a record
# ---------------------------------------------------------------------------

# The keys schema version 1 used for references to other records, and the
# names version 2 gives them: a reference is `<thing>_id`, a list of them
# `<thing>_ids` (AGENTS.md, "Conventions from Rails"). No old name is used by
# two kinds of record for different things, so one table serves all five.
VERSION_1_KEY_NAMES = {
    "contributor": "contributor_id",
    "work_block": "work_block_id",
    "continues_work_block": "continues_work_block_id",
    "claude_sessions": "claude_session_ids",
    "claude_session": "claude_session_id",
    "other_work_blocks_lost_transcripts": "other_work_block_ids_that_lost_transcripts",
}


def upgrade_to_current_schema(values: dict[str, Any]) -> dict[str, Any]:
    """Return a file's parsed values in the current schema's shape, so one reader serves every version.

    Record files are kept for good and goodall cannot rebuild them, so a
    file is never rewritten to a newer shape (ADR 0028): each parse calls
    this on what it read, and the record built from the result is in the
    current shape, with `schema_version` set to SCHEMA_VERSION, while the
    file on disk keeps the shape it was written in. A record read this way
    and written out again is written in the current shape: `goodall stop`
    does that with the marker of a work block an older goodall started,
    and the result is a new file in the record repo, not the old one changed.

    The steps run one after another, each from one version to the next, so
    a version 1 file passes through version 2 on its way to 3. Version 1
    differs from version 2 only in the names of the keys in
    VERSION_1_KEY_NAMES; version 2 differs from version 3 only in what
    version 3 added, so its step changes nothing but the number. Any other
    version is returned as it is, so validation can report a version this
    goodall does not know. `values` itself is never changed.
    """
    upgraded = values
    if schema_version_is(upgraded, 1):
        upgraded = upgrade_version_1_to_2(upgraded)
    if schema_version_is(upgraded, 2):
        upgraded = {**upgraded, "schema_version": 3}
    return upgraded


def schema_version_is(values: dict[str, Any], version: int) -> bool:
    """True when `values` holds exactly this whole-number `schema_version`."""
    schema_version = values.get("schema_version")
    # bool is a kind of int in Python, so `true` would otherwise equal 1.
    return not isinstance(schema_version, bool) and schema_version == version


def upgrade_version_1_to_2(values: dict[str, Any]) -> dict[str, Any]:
    """Rename the keys in VERSION_1_KEY_NAMES to their version 2 names.

    A version 1 file that already holds a key under its new name keeps both,
    and the old one is then reported as unknown, rather than one silently
    replacing the other.
    """
    upgraded: dict[str, Any] = {}
    for key, value in values.items():
        new_key = VERSION_1_KEY_NAMES.get(key)
        if new_key is None or new_key in values:
            upgraded[key] = value
        else:
            upgraded[new_key] = value
    # The step goes from version 1 to version 2, not to whatever is current:
    # the next version's own step runs after this one (ADR 0028).
    upgraded["schema_version"] = 2
    return upgraded


# The fields of an intervention that a note does not have. An intervention
# read as a note keeps them in `Note.kept_fields`, by these names.
INTERVENTION_FIELDS_KEPT = ("claude_session_id", "category", "decision", "interrupted", "question_outcome")


def upgrade_journal_entry_to_note(values: dict[str, Any]) -> dict[str, Any]:
    """Return a journal entry's header values as a note's: the step from a journal entry to a note (ADR 0029).

    A journal entry has no moment apart from when it was written, so its
    `occurred_at` is its `written_at`. Nothing else changes. `values` is the
    header in the current schema version's names, and is never changed.
    """
    upgraded = dict(values)
    upgraded["record_type"] = NOTE_RECORD_TYPE
    if "written_at" in values:
        upgraded["occurred_at"] = values["written_at"]
    return upgraded


def upgrade_intervention_to_note(values: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Split an intervention's header values into a note's, and the fields a note does not have (ADR 0029).

    The step from an intervention to a note. An intervention already has
    `occurred_at`, the moment it happened, and keeps it. Its own fields
    (INTERVENTION_FIELDS_KEPT) are returned apart, as they were written,
    so the note can keep them where a reader still finds them rather than
    drop them silently. `values` is the header in the current schema
    version's names, and is never changed.
    """
    upgraded: dict[str, Any] = {}
    kept: dict[str, Any] = {}
    for key, value in values.items():
        if key in INTERVENTION_FIELDS_KEPT:
            kept[key] = value
        else:
            upgraded[key] = value
    upgraded["record_type"] = NOTE_RECORD_TYPE
    return upgraded, kept


def parse_note(text: str) -> ParseResult[Note]:
    """Read the text of a note file, or of a journal entry or intervention written before notes existed.

    An older file is upgraded in memory, one step at a time (ADR 0028):
    first its schema version (`upgrade_to_current_schema`), then its kind
    (`upgrade_journal_entry_to_note` or `upgrade_intervention_to_note`),
    so code past this function sees only notes. The file is never changed.
    """
    problems: list[RecordProblem] = []
    split = _split_markdown_record(text, problems)
    if split is None:
        return ParseResult(record=None, problems=problems)
    header, body = split

    values = upgrade_to_current_schema(header)
    upgraded_from = None
    kept_values: dict[str, Any] = {}
    if values.get("record_type") == JOURNAL_ENTRY_RECORD_TYPE:
        upgraded_from = JOURNAL_ENTRY_RECORD_TYPE
        values = upgrade_journal_entry_to_note(values)
    elif values.get("record_type") == INTERVENTION_RECORD_TYPE:
        upgraded_from = INTERVENTION_RECORD_TYPE
        values, kept_values = upgrade_intervention_to_note(values)

    reader = _FieldReader(values, problems)
    _check_record_type(reader, NOTE_RECORD_TYPE)
    schema_version = reader.schema_version()
    record_id = reader.text("id")
    contributor_id = reader.text("contributor_id")
    occurred_at = reader.timestamp("occurred_at")
    written_at = reader.timestamp("written_at")
    work_block_id = reader.optional_text("work_block_id")
    reader.report_unknown_keys()
    kept_fields: dict[str, str] = {}
    kept_reader = _FieldReader(kept_values, problems)
    for key in kept_values:
        kept_value = kept_reader.optional_text(key)
        if kept_value is not None:
            kept_fields[key] = kept_value

    if schema_version is None or record_id is None or contributor_id is None:
        return ParseResult(record=None, problems=problems)
    if occurred_at is None or written_at is None:
        return ParseResult(record=None, problems=problems)
    note = Note(
        schema_version=schema_version,
        id=record_id,
        contributor_id=contributor_id,
        occurred_at=occurred_at,
        written_at=written_at,
        work_block_id=work_block_id,
        body=body,
        upgraded_from=upgraded_from,
        kept_fields=kept_fields,
    )
    return ParseResult(record=note, problems=problems)


def parse_mistake(text: str) -> ParseResult[Mistake]:
    """Read the text of a marked mistake's file, which the person may also have edited by hand."""
    problems: list[RecordProblem] = []
    split = _split_markdown_record(text, problems)
    if split is None:
        return ParseResult(record=None, problems=problems)
    header, body = split
    values = upgrade_to_current_schema(header)
    reader = _FieldReader(values, problems)
    _check_record_type(reader, MISTAKE_RECORD_TYPE)
    schema_version = reader.schema_version()
    record_id = reader.text("id")
    contributor_id = reader.text("contributor_id")
    marked_at = reader.timestamp("marked_at")
    work_block_id = reader.optional_text("work_block_id")
    impact = reader.text("impact")
    made_by = reader.text("made_by")
    caught = reader.text("caught")
    origin_tables = reader.optional_table_list("mistake_origin")
    reader.report_unknown_keys()

    mistake_origin: list[MistakeOrigin] = []
    for table_number, table in enumerate(origin_tables):
        origin_reader = _FieldReader(table, problems, prefix=f"mistake_origin[{table_number}].")
        kept_in = origin_reader.text("kept_in")
        path = origin_reader.text("path")
        position = origin_reader.optional_whole_number("position")
        content_block = origin_reader.optional_whole_number("content_block")
        kind = origin_reader.optional_text("kind")
        origin_reader.report_unknown_keys()
        if kept_in is not None and path is not None:
            mistake_origin.append(MistakeOrigin(kept_in, path, position, content_block, kind))

    if schema_version is None or record_id is None or contributor_id is None or marked_at is None:
        return ParseResult(record=None, problems=problems)
    if impact is None or made_by is None or caught is None:
        return ParseResult(record=None, problems=problems)
    mistake_text, postmortem_summary = split_postmortem_summary(body)
    mistake = Mistake(
        schema_version=schema_version,
        id=record_id,
        contributor_id=contributor_id,
        marked_at=marked_at,
        work_block_id=work_block_id,
        impact=impact,
        made_by=made_by,
        caught=caught,
        mistake_origin=tuple(mistake_origin),
        text=mistake_text,
        postmortem_summary=postmortem_summary,
    )
    return ParseResult(record=mistake, problems=problems)


def split_postmortem_summary(body: str) -> tuple[str, str | None]:
    """Split a marked mistake's body at the first POSTMORTEM_HEADING line: (prose, summary or None).

    A heading with nothing under it gives None, as if it were not there.
    """
    lines = body.split("\n")
    for line_number, line in enumerate(lines):
        if line.strip() == POSTMORTEM_HEADING:
            mistake_text = "\n".join(lines[:line_number]).strip("\n")
            summary = "\n".join(lines[line_number + 1 :]).strip("\n")
            if summary.strip() == "":
                return mistake_text, None
            return mistake_text, summary
    return body, None


def parse_agent_briefing(text: str) -> ParseResult[AgentBriefing]:
    """Read the text of an agent briefing's record, with its body exactly as goodall wrote it."""
    problems: list[RecordProblem] = []
    split = _split_markdown_record(text, problems)
    if split is None:
        return ParseResult(record=None, problems=problems)
    header, _ = split
    values = upgrade_to_current_schema(header)
    reader = _FieldReader(values, problems)
    _check_record_type(reader, AGENT_BRIEFING_RECORD_TYPE)
    schema_version = reader.schema_version()
    record_id = reader.text("id")
    contributor_id = reader.text("contributor_id")
    written_at = reader.timestamp("written_at")
    written_to = reader.text("written_to")
    work_block_ids = reader.text_list("work_block_ids")
    quoted_tables = reader.optional_table_list("quoted_mistake")
    reader.report_unknown_keys()

    quoted_mistakes: list[QuotedMistake] = []
    for table_number, table in enumerate(quoted_tables):
        quoted_reader = _FieldReader(table, problems, prefix=f"quoted_mistake[{table_number}].")
        mistake_id = quoted_reader.text("mistake_id")
        version = quoted_reader.text("version")
        quoted_reader.report_unknown_keys()
        if mistake_id is not None and version is not None:
            quoted_mistakes.append(QuotedMistake(mistake_id, version))

    if schema_version is None or record_id is None or contributor_id is None or written_at is None:
        return ParseResult(record=None, problems=problems)
    if written_to is None or work_block_ids is None:
        return ParseResult(record=None, problems=problems)
    briefing = AgentBriefing(
        schema_version=schema_version,
        id=record_id,
        contributor_id=contributor_id,
        written_at=written_at,
        written_to=written_to,
        work_block_ids=tuple(work_block_ids),
        quoted_mistakes=tuple(quoted_mistakes),
        text=exact_body(text),
    )
    return ParseResult(record=briefing, problems=problems)


def exact_body(text: str) -> str:
    """Everything after a Markdown record's closing `+++` line and the one blank line goodall puts after it.

    Nothing else is taken away, so an agent briefing's text comes back byte
    for byte: blank lines at its end, and a carriage return inside it, are
    kept, which the body `_split_markdown_record` gives does not do. Called
    on text that `_split_markdown_record` has already read, so the header is
    known to be closed.
    """
    lines = text.split("\n")
    for line_number in range(1, len(lines)):
        if lines[line_number].strip() == HEADER_FENCE:
            rest = "\n".join(lines[line_number + 1 :])
            return rest.removeprefix("\n")
    return ""


def parse_work_block_fix(text: str) -> ParseResult[WorkBlockFix]:
    """Read the text of a work block fix file."""
    problems: list[RecordProblem] = []
    values = _load_json_object(text, problems)
    if values is None:
        return ParseResult(record=None, problems=problems)

    reader = _FieldReader(upgrade_to_current_schema(values), problems)
    _check_record_type(reader, WORK_BLOCK_FIX_RECORD_TYPE)
    schema_version = reader.schema_version()
    record_id = reader.text("id")
    contributor_id = reader.text("contributor_id")
    written_at = reader.timestamp("written_at")
    work_block_id = reader.text("work_block_id")
    workstream = reader.optional_text("workstream")
    reader.report_unknown_keys()

    required_values = [schema_version, record_id, contributor_id, written_at, work_block_id]
    if None in required_values:
        return ParseResult(record=None, problems=problems)
    # The checks above guarantee these; the asserts tell the type checker.
    assert schema_version is not None and record_id is not None and contributor_id is not None
    assert written_at is not None and work_block_id is not None
    fix = WorkBlockFix(
        schema_version=schema_version,
        id=record_id,
        contributor_id=contributor_id,
        written_at=written_at,
        work_block_id=work_block_id,
        workstream=workstream,
    )
    return ParseResult(record=fix, problems=problems)


def parse_deleted_work_block(text: str) -> ParseResult[DeletedWorkBlock]:
    """Read the text of a deleted work block's file."""
    problems: list[RecordProblem] = []
    values = _load_json_object(text, problems)
    if values is None:
        return ParseResult(record=None, problems=problems)

    reader = _FieldReader(upgrade_to_current_schema(values), problems)
    _check_record_type(reader, DELETED_WORK_BLOCK_RECORD_TYPE)
    schema_version = reader.schema_version()
    record_id = reader.text("id")
    contributor_id = reader.text("contributor_id")
    deleted_at = reader.timestamp("deleted_at")
    other_work_block_ids = reader.text_list("other_work_block_ids_that_lost_transcripts")
    reader.report_unknown_keys()

    if None in [schema_version, record_id, contributor_id, deleted_at, other_work_block_ids]:
        return ParseResult(record=None, problems=problems)
    # The checks above guarantee these; the asserts tell the type checker.
    assert schema_version is not None and record_id is not None and contributor_id is not None
    assert deleted_at is not None and other_work_block_ids is not None
    deleted = DeletedWorkBlock(
        schema_version=schema_version,
        id=record_id,
        contributor_id=contributor_id,
        deleted_at=deleted_at,
        other_work_block_ids_that_lost_transcripts=tuple(other_work_block_ids),
    )
    return ParseResult(record=deleted, problems=problems)


def parse_teardown(text: str) -> ParseResult[Teardown]:
    """Read the text of a teardown's file.

    Teardowns were first written at schema version 2, so no older shape of
    one exists. The file still goes through `upgrade_to_current_schema`, as
    every record does, so that a later version's step applies to it too
    (ADR 0028).
    """
    problems: list[RecordProblem] = []
    values = _load_json_object(text, problems)
    if values is None:
        return ParseResult(record=None, problems=problems)

    reader = _FieldReader(upgrade_to_current_schema(values), problems)
    _check_record_type(reader, TEARDOWN_RECORD_TYPE)
    schema_version = reader.schema_version()
    record_id = reader.text("id")
    contributor_id = reader.text("contributor_id")
    removed_at = reader.timestamp("removed_at")
    removed = reader.text_list("removed")
    left_in_place = reader.text_list("left_in_place")
    step_tables = reader.optional_table_list("account_steps")
    reader.report_unknown_keys()

    account_steps: list[AccountStep] = []
    for table_number, table in enumerate(step_tables):
        step_reader = _FieldReader(table, problems, prefix=f"account_steps[{table_number}].")
        step = step_reader.text("step")
        outcome = step_reader.text("outcome")
        step_reader.report_unknown_keys()
        if step is not None and outcome is not None:
            account_steps.append(AccountStep(step, outcome))

    if None in [schema_version, record_id, contributor_id, removed_at, removed, left_in_place]:
        return ParseResult(record=None, problems=problems)
    # The checks above guarantee these; the asserts tell the type checker.
    assert schema_version is not None and record_id is not None and contributor_id is not None
    assert removed_at is not None and removed is not None and left_in_place is not None
    teardown = Teardown(
        schema_version=schema_version,
        id=record_id,
        contributor_id=contributor_id,
        removed_at=removed_at,
        removed=tuple(removed),
        left_in_place=tuple(left_in_place),
        account_steps=tuple(account_steps),
    )
    return ParseResult(record=teardown, problems=problems)


def json_record_type(text: str) -> str | None:
    """The `record_type` a JSON record's text gives, or None when it is not a JSON object with one.

    The `work-blocks/` folder holds work block records and deleted work
    blocks side by side, so a reader asks this first to know which to parse.
    """
    try:
        values = json.loads(text)
    except json.JSONDecodeError:
        return None
    if not isinstance(values, dict):
        return None
    record_type = values.get("record_type")
    if not isinstance(record_type, str):
        return None
    return record_type


def _load_json_object(text: str, problems: list[RecordProblem]) -> dict[str, Any] | None:
    """Read a JSON record's text as one object; None, with a problem added, when it is not one."""
    try:
        values = json.loads(text)
    except json.JSONDecodeError as error:
        problems.append(
            RecordProblem(
                "",
                f"The file is not valid JSON: {error.msg} at line {error.lineno}, column {error.colno}; "
                "correct that line.",
            )
        )
        return None
    if not isinstance(values, dict):
        problems.append(RecordProblem("", "The file must hold one JSON object, between { and }; wrap it in braces."))
        return None
    return values


def parse_work_block_record(text: str) -> ParseResult[WorkBlockRecord]:
    """Read the text of a work block record file."""
    problems: list[RecordProblem] = []
    values = _load_json_object(text, problems)
    if values is None:
        return ParseResult(record=None, problems=problems)

    reader = _FieldReader(upgrade_to_current_schema(values), problems)
    _check_record_type(reader, WORK_BLOCK_RECORD_TYPE)
    schema_version = reader.schema_version()
    record_id = reader.text("id")
    contributor_id = reader.text("contributor_id")
    workstream = reader.text("workstream")
    started_at = reader.timestamp("started_at")
    ended_at = reader.optional_timestamp("ended_at")
    end_state = reader.optional_text("end_state")
    machine = _read_machine_facts(reader)
    claude_session_ids = reader.text_list("claude_session_ids")
    telemetry = reader.optional_text("telemetry")
    account_mode = reader.optional_text("account_mode")
    continues_work_block_id = reader.optional_text("continues_work_block_id")
    antigravity_conversation_ids = reader.optional_text_list("antigravity_conversation_ids")
    time_limit_minutes = reader.optional_whole_number("time_limit_minutes")
    time_limit_extended_at = reader.optional_timestamp_list("time_limit_extended_at")
    time_limit_lifted_at = reader.optional_timestamp("time_limit_lifted_at")
    codex_thread_ids = reader.optional_text_list("codex_thread_ids")
    reader.report_unknown_keys()

    required_values = [schema_version, record_id, contributor_id, workstream, started_at, machine, claude_session_ids]
    if None in required_values:
        return ParseResult(record=None, problems=problems)
    # The checks above guarantee these; the asserts tell the type checker.
    assert schema_version is not None and record_id is not None and contributor_id is not None
    assert workstream is not None and started_at is not None
    assert machine is not None and claude_session_ids is not None
    work_block = WorkBlockRecord(
        schema_version=schema_version,
        id=record_id,
        contributor_id=contributor_id,
        workstream=workstream,
        started_at=started_at,
        ended_at=ended_at,
        end_state=end_state,
        machine=machine,
        claude_session_ids=tuple(claude_session_ids),
        telemetry=telemetry,
        account_mode=account_mode,
        continues_work_block_id=continues_work_block_id,
        antigravity_conversation_ids=tuple(antigravity_conversation_ids or ()),
        time_limit_minutes=time_limit_minutes,
        time_limit_extended_at=tuple(time_limit_extended_at or ()),
        codex_thread_ids=tuple(codex_thread_ids or ()),
        time_limit_lifted_at=time_limit_lifted_at,
    )
    return ParseResult(record=work_block, problems=problems)


def _read_machine_facts(reader: "_FieldReader") -> MachineFacts | None:
    """Read the `machine` object of a work block record."""
    reader.keys_read.add("machine")
    if "machine" not in reader.values:
        reader.problems.append(RecordProblem("machine", "machine is missing; add it."))
        return None
    machine_values = reader.values["machine"]
    if not isinstance(machine_values, dict):
        reader.problems.append(
            RecordProblem("machine", "machine must be an object, between { and }, holding the machine facts.")
        )
        return None
    # Problems inside `machine` are reported as `machine.hostname` and so on.
    machine_reader = _FieldReader(machine_values, reader.problems, prefix="machine.")
    hostname = machine_reader.text("hostname")
    macos_version = machine_reader.optional_text("macos_version")
    goodall_version = machine_reader.text("goodall_version")
    claude_code_version = machine_reader.optional_text("claude_code_version")
    machine_reader.report_unknown_keys()
    if hostname is None or goodall_version is None:
        return None
    return MachineFacts(hostname, macos_version, goodall_version, claude_code_version)


def _split_markdown_record(text: str, problems: list[RecordProblem]) -> tuple[dict[str, Any], str] | None:
    """Split a Markdown record into its parsed header and its body.

    Returns None, with a problem added, if the header is missing or is not
    valid TOML. The body is everything after the closing `+++` line, without
    the blank lines around it.
    """
    # A file saved on Windows has \r\n line endings; treat them as \n.
    lines = text.replace("\r\n", "\n").split("\n")
    if not lines or lines[0].strip() != HEADER_FENCE:
        problems.append(
            RecordProblem("", f"The file does not start with a `{HEADER_FENCE}` line; put the metadata header first.")
        )
        return None
    closing_line_number = None
    for line_number in range(1, len(lines)):
        if lines[line_number].strip() == HEADER_FENCE:
            closing_line_number = line_number
            break
    if closing_line_number is None:
        problems.append(
            RecordProblem("", f"The metadata header is never closed; add a `{HEADER_FENCE}` line after it.")
        )
        return None

    header_text = "\n".join(lines[1:closing_line_number])
    try:
        header = tomllib.loads(header_text)
    except tomllib.TOMLDecodeError as error:
        # The trap: tomllib counts lines from the start of the header, which
        # is line 2 of the file, so its line number is one too small for a
        # person looking at the file. Python 3.12 gives the position only
        # inside the message text, so it is read back out of that.
        message = str(error)
        position = re.search(r"\(at line (\d+), column (\d+)\)", message)
        where = "in the metadata header"
        if position is not None:
            file_line = int(position.group(1)) + 1
            where = f"at line {file_line} of the file"
            message = message[: position.start()].strip()
        problems.append(
            RecordProblem("", f"The metadata header is not valid TOML {where}: {message}. Correct that line.")
        )
        return None
    body = "\n".join(lines[closing_line_number + 1 :]).strip("\n")
    return header, body


def _check_record_type(reader: "_FieldReader", expected: str) -> None:
    """Report a file whose `record_type` is not the kind being read."""
    record_type = reader.text("record_type")
    if record_type is not None and record_type != expected:
        reader.problems.append(
            RecordProblem(
                "record_type",
                f"record_type is {record_type!r} but this file is read as {expected!r}; "
                "move the file to the right folder or correct record_type.",
            )
        )


class _FieldReader:
    """Takes typed values out of a parsed header or JSON object, noting problems.

    Each method returns the value, or None after adding a problem. At the end,
    `report_unknown_keys` reports every key no method asked for, so a
    misspelled key is never silently ignored. `prefix` is put before field
    names in problems, so a problem inside `machine` names `machine.hostname`.
    """

    def __init__(self, values: dict[str, Any], problems: list[RecordProblem], prefix: str = "") -> None:
        self.values = values
        self.problems = problems
        self.prefix = prefix
        self.keys_read: set[str] = set()

    def _add(self, key: str, message: str) -> None:
        name = self.prefix + key
        self.problems.append(RecordProblem(name, f"{name} {message}"))

    def schema_version(self) -> int | None:
        self.keys_read.add("schema_version")
        if "schema_version" not in self.values:
            self._add("schema_version", f"is missing; add schema_version = {SCHEMA_VERSION}.")
            return None
        value = self.values["schema_version"]
        # bool is a kind of int in Python, so `true` would otherwise pass.
        if isinstance(value, bool) or not isinstance(value, int):
            self._add("schema_version", f"must be a whole number; write {SCHEMA_VERSION}.")
            return None
        return value

    def text(self, key: str) -> str | None:
        self.keys_read.add(key)
        if key not in self.values:
            self._add(key, "is missing; add it.")
            return None
        return self._as_text(key, self.values[key])

    def optional_text(self, key: str) -> str | None:
        self.keys_read.add(key)
        value = self.values.get(key)
        if value is None:
            return None
        return self._as_text(key, value)

    def _as_text(self, key: str, value: object) -> str | None:
        if not isinstance(value, str):
            self._add(key, "must be text in double quotes; quote it.")
            return None
        return value

    def text_list(self, key: str) -> list[str] | None:
        self.keys_read.add(key)
        if key not in self.values:
            self._add(key, "is missing; add it, as [] if there are none.")
            return None
        value = self.values[key]
        if not isinstance(value, list):
            self._add(key, 'must be a list in square brackets, like ["first", "second"]; correct it.')
            return None
        for item in value:
            if not isinstance(item, str):
                self._add(key, "must hold only text in double quotes; quote each item.")
                return None
        return value

    def optional_text_list(self, key: str) -> list[str] | None:
        """A list of text that may be left out; None when it is, or when it is not a list of text (reported)."""
        if key not in self.values:
            self.keys_read.add(key)
            return None
        return self.text_list(key)

    def optional_whole_number(self, key: str) -> int | None:
        self.keys_read.add(key)
        value = self.values.get(key)
        if value is None:
            return None
        # bool is a kind of int in Python, so `true` would otherwise pass.
        if isinstance(value, bool) or not isinstance(value, int):
            self._add(key, "must be a whole number, without quotes; correct it.")
            return None
        return value

    def optional_timestamp_list(self, key: str) -> list[datetime] | None:
        """A list of UTC timestamps that may be left out; None when it is, or when an item is not one (reported)."""
        self.keys_read.add(key)
        value = self.values.get(key)
        if value is None:
            return None
        if not isinstance(value, list):
            self._add(key, f'must be a list in square brackets, like ["{EXAMPLE_TIMESTAMP}"]; correct it.')
            return None
        moments = []
        for item in value:
            moment = self._as_timestamp(key, item)
            if moment is None:
                return None
            moments.append(moment)
        return moments

    def optional_table_list(self, key: str) -> list[dict[str, Any]]:
        """A TOML array of tables (`[[key]]`) that may be left out; empty when it is, or is not one (reported)."""
        self.keys_read.add(key)
        value = self.values.get(key)
        if value is None:
            return []
        if not isinstance(value, list):
            self._add(key, f"must be written as [[{key}]] tables, one for each; correct it.")
            return []
        tables: list[dict[str, Any]] = []
        for item in value:
            if not isinstance(item, dict):
                self._add(key, f"must be written as [[{key}]] tables, one for each; correct it.")
                return []
            tables.append(item)
        return tables

    def timestamp(self, key: str) -> datetime | None:
        self.keys_read.add(key)
        if key not in self.values:
            self._add(key, "is missing; add it.")
            return None
        return self._as_timestamp(key, self.values[key])

    def optional_timestamp(self, key: str) -> datetime | None:
        self.keys_read.add(key)
        value = self.values.get(key)
        if value is None:
            return None
        return self._as_timestamp(key, value)

    def _as_timestamp(self, key: str, value: object) -> datetime | None:
        """Accept a TOML date-time or a text timestamp, as long as it has a time zone.

        TOML gives a datetime object for an unquoted date-time; JSON, and a
        quoted TOML value, give text. Both are accepted so a hand-edited file
        is not rejected over quoting. The result is always in UTC.
        """
        how_to_fix = f"write it in UTC like {EXAMPLE_TIMESTAMP}"
        if isinstance(value, str):
            if not TIMESTAMP_PATTERN.fullmatch(value):
                self._add(key, f"is not a UTC timestamp; {how_to_fix}.")
                return None
            return datetime.fromisoformat(value)
        if isinstance(value, datetime):
            if value.utcoffset() is None:
                self._add(key, f"has no time zone; {how_to_fix}, ending in Z.")
                return None
            return value.astimezone(UTC)
        self._add(key, f"is not a timestamp; {how_to_fix}.")
        return None

    def report_unknown_keys(self) -> None:
        for key in self.values:
            if key not in self.keys_read:
                self._add(key, "is not a field of this record; remove it or correct its spelling.")


# ---------------------------------------------------------------------------
# Validating a record's values
# ---------------------------------------------------------------------------

# A contributor id or a workstream: lowercase words
# joined by hyphens, like `ada-lovelace` or `go-to-market`. They appear in
# file names, so they are kept to characters every filesystem accepts, and an
# email address can never pass for one.
IDENTIFIER_PATTERN = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
IDENTIFIER_MAXIMUM_LENGTH = 64

# A record id, as made by `make_record_id`.
RECORD_ID_PATTERN = re.compile(r"\d{8}T\d{6}Z-[a-z0-9]+(-[a-z0-9]+)*-[0-9a-f]{8}")
EXAMPLE_RECORD_ID = "20261116T093000Z-ada-lovelace-7f3a9c2e"

# A git commit id in full: 40 hexadecimal characters, or 64 in a repository
# that uses SHA-256. Git writes them in lowercase.
COMMIT_ID_PATTERN = re.compile(r"[0-9a-f]{40}([0-9a-f]{24})?")

# A Claude Code session id, which is a UUID. An Antigravity conversation id and
# a Codex thread id have the same form, so they are checked against it too
# (goodall.capture.codex_family takes its THREAD_ID_PATTERN from here).
CLAUDE_SESSION_ID_PATTERN = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")

# Something that looks like an email address. No structured value in a
# record may hold one: the roster identifies people by contributor id. A
# note's prose is the one exception (ADR 0031): it is the person's own
# account, an email address is often the plainest way to say who, and the
# Scout export leaves a note's prose out until redaction exists.
EMAIL_PATTERN = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")


def looks_like_a_secret(text: str) -> bool:
    """True when `text` holds a key in a format goodall recognizes (goodall.core.quoting.KEY_FORMATS).

    This is a safety net for a value pasted by mistake, not a guarantee: it
    refuses the formats on that one list, and a secret in any other shape
    passes. The real protection is that secrets stay in the secrets manager
    (ADR 0010). A caller reports a match without repeating the value.
    """
    return key_format_in(text) is not None


def validate_record(
    record: Record,
    contributor_ids: Collection[str] | None = None,
    workstreams: Collection[str] | None = None,
) -> list[RecordProblem]:
    """Return every problem with `record`'s values; an empty list means it is valid.

    The two optional lists come from the eval config: its roster's ids and
    its workstreams. Pass them to check the record against this eval; leave
    one out (None) to check only that the value is well formed. Never raises.
    """
    checker = _Checker()
    checker.schema_version(record.schema_version)
    checker.record_id("id", record.id)
    checker.identifier("contributor_id", record.contributor_id, contributor_ids, "the roster in eval.toml")

    if isinstance(record, WorkBlockRecord):
        _validate_work_block_record(checker, record, workstreams)
    elif isinstance(record, WorkBlockFix):
        _validate_work_block_fix(checker, record, workstreams)
    elif isinstance(record, DeletedWorkBlock):
        checker.timestamp("deleted_at", record.deleted_at)
        for other_work_block in record.other_work_block_ids_that_lost_transcripts:
            checker.record_id("other_work_block_ids_that_lost_transcripts", other_work_block)
    elif isinstance(record, Mistake):
        _validate_mistake(checker, record)
    elif isinstance(record, AgentBriefing):
        _validate_agent_briefing(checker, record)
    elif isinstance(record, Teardown):
        checker.timestamp("removed_at", record.removed_at)
        for item in record.removed:
            checker.one_of("removed", item, TEARDOWN_ITEMS)
        for item in record.left_in_place:
            checker.one_of("left_in_place", item, TEARDOWN_ITEMS)
        for account_step in record.account_steps:
            checker.one_of("account_steps.step", account_step.step, ACCOUNT_STEP_IDS)
            checker.one_of("account_steps.outcome", account_step.outcome, ACCOUNT_STEP_OUTCOMES)
    else:
        _validate_note(checker, record)
    return checker.problems


def _validate_work_block_record(
    checker: "_Checker", record: WorkBlockRecord, workstreams: Collection[str] | None
) -> None:
    if record.workstream == UNKNOWN_WORKSTREAM:
        if record.end_state != "abnormal":
            checker.add(
                "workstream",
                f"workstream is {UNKNOWN_WORKSTREAM}, which goodall records only for a work block that ended "
                "abnormal; use one of the workstreams in eval.toml.",
            )
    else:
        checker.identifier("workstream", record.workstream, workstreams, "the workstreams in eval.toml")
    started_at_valid = checker.timestamp("started_at", record.started_at)
    if record.ended_at is None and record.end_state is None:
        # A work block that is still running.
        pass
    elif record.ended_at is None or record.end_state is None:
        checker.add(
            "end_state",
            "end_state and ended_at go together: set both or neither (neither while the work block is running).",
        )
    else:
        ended_at_valid = checker.timestamp("ended_at", record.ended_at)
        checker.one_of("end_state", record.end_state, END_STATES)
        if started_at_valid and ended_at_valid and record.ended_at < record.started_at:
            checker.add("ended_at", "ended_at is before started_at; correct whichever time is wrong.")

    machine = record.machine
    checker.required_text("machine.hostname", machine.hostname)
    if machine.macos_version is not None:
        checker.required_text("machine.macos_version", machine.macos_version)
    checker.required_text("machine.goodall_version", machine.goodall_version)
    if machine.claude_code_version is not None:
        checker.required_text("machine.claude_code_version", machine.claude_code_version)
    for claude_session in record.claude_session_ids:
        checker.claude_session("claude_session_ids", claude_session)
    for conversation in record.antigravity_conversation_ids:
        checker.antigravity_conversation("antigravity_conversation_ids", conversation)
    for thread in record.codex_thread_ids:
        checker.codex_thread("codex_thread_ids", thread)
    if record.telemetry is not None and record.telemetry not in TELEMETRY_STATES:
        checker.add(
            "telemetry",
            "telemetry must be captured, incomplete or missing, or left out when goodall does not say; correct it.",
        )
    if record.account_mode is not None and record.account_mode not in ACCOUNT_MODES:
        checker.add(
            "account_mode",
            "account_mode must be dedicated or mixed, or left out in a record written before goodall recorded it; "
            "correct it.",
        )
    checker.optional_record_id("continues_work_block_id", record.continues_work_block_id)
    if record.continues_work_block_id == record.id:
        checker.add(
            "continues_work_block_id",
            "continues_work_block_id names this work block itself; it must name the earlier, paused work block, or be "
            "left out.",
        )
    _validate_time_limit(checker, record, started_at_valid)


def _validate_time_limit(checker: "_Checker", record: WorkBlockRecord, started_at_valid: bool) -> None:
    """Check `time_limit_minutes`, `time_limit_extended_at`, and that only a work block with a limit timed out."""
    limit = record.time_limit_minutes
    if limit is not None and not 1 <= limit <= LONGEST_TIME_LIMIT_MINUTES:
        # The upper bound matters as well as the lower: a huge value would
        # overflow the deadline's arithmetic on the hook path.
        checker.add(
            "time_limit_minutes",
            f"time_limit_minutes must be a whole number of minutes, from 1 to {LONGEST_TIME_LIMIT_MINUTES}, or left "
            "out when the work block had no time limit; correct it.",
        )
    if record.end_state == TIMED_OUT_END_STATE and record.time_limit_minutes is None:
        checker.add(
            "end_state",
            "end_state is timed_out, but the record has no time_limit_minutes; a work block times out only at its "
            "time limit, so add it or correct end_state.",
        )
    _validate_time_limit_lifted(checker, record, started_at_valid)
    if not record.time_limit_extended_at:
        return
    if record.time_limit_minutes is None:
        checker.add(
            "time_limit_extended_at",
            "time_limit_extended_at lists extensions of a time limit, but the record has no time_limit_minutes; add "
            "it or remove the extensions.",
        )
        return
    for extended_at in record.time_limit_extended_at:
        if not checker.timestamp("time_limit_extended_at", extended_at):
            return
        if started_at_valid and extended_at < record.started_at:
            checker.add(
                "time_limit_extended_at",
                "An extension in time_limit_extended_at is before started_at; correct whichever time is wrong.",
            )
            return


def _validate_time_limit_lifted(checker: "_Checker", record: WorkBlockRecord, started_at_valid: bool) -> None:
    """Check `time_limit_lifted_at`: only a work block with a limit has one, and not before it started."""
    lifted_at = record.time_limit_lifted_at
    if lifted_at is None:
        return
    if record.time_limit_minutes is None:
        checker.add(
            "time_limit_lifted_at",
            "time_limit_lifted_at says the time limit was lifted, but the record has no time_limit_minutes; add it "
            "or remove time_limit_lifted_at.",
        )
        return
    if not checker.timestamp("time_limit_lifted_at", lifted_at):
        return
    if started_at_valid and lifted_at < record.started_at:
        checker.add(
            "time_limit_lifted_at", "time_limit_lifted_at is before started_at; correct whichever time is wrong."
        )
    if record.end_state == TIMED_OUT_END_STATE:
        checker.add(
            "end_state",
            "end_state is timed_out, but time_limit_lifted_at says the time limit was lifted, so there was no "
            "deadline to time out at; correct whichever is wrong.",
        )


def _validate_work_block_fix(checker: "_Checker", record: WorkBlockFix, workstreams: Collection[str] | None) -> None:
    checker.timestamp("written_at", record.written_at)
    checker.record_id("work_block_id", record.work_block_id)
    if record.workstream is None:
        checker.add("workstream", "A work block fix must give at least one corrected value; add workstream.")
    elif record.workstream == UNKNOWN_WORKSTREAM:
        checker.add(
            "workstream",
            f"workstream is {UNKNOWN_WORKSTREAM}, the placeholder goodall records when it cannot tell; a fix "
            "must name one of the workstreams in eval.toml.",
        )
    else:
        checker.identifier("workstream", record.workstream, workstreams, "the workstreams in eval.toml")


def _validate_note(checker: "_Checker", record: Note) -> None:
    occurred_at_valid = checker.timestamp("occurred_at", record.occurred_at)
    written_at_valid = checker.timestamp("written_at", record.written_at)
    if occurred_at_valid and written_at_valid and record.occurred_at > record.written_at:
        checker.add(
            "occurred_at",
            "occurred_at is later than written_at, but a note is about a moment that has already happened; "
            "correct whichever time is wrong.",
        )
    checker.optional_record_id("work_block_id", record.work_block_id)
    # Kept from an older file as it was written, so checked only for what
    # may never be published.
    for key, value in record.kept_fields.items():
        checker.publishable(key, value)
    checker.note_body(record.body)


def _validate_mistake(checker: "_Checker", record: Mistake) -> None:
    checker.timestamp("marked_at", record.marked_at)
    checker.optional_record_id("work_block_id", record.work_block_id)
    checker.one_of("impact", record.impact, IMPACTS)
    checker.one_of("made_by", record.made_by, MADE_BY)
    checker.one_of("caught", record.caught, CAUGHT)
    for table_number, origin in enumerate(record.mistake_origin):
        where = f"mistake_origin[{table_number}]."
        checker.required_text(where + "kept_in", origin.kept_in)
        checker.required_text(where + "path", origin.path)
        if origin.kind is not None:
            checker.required_text(where + "kind", origin.kind)
        for name, number in [("position", origin.position), ("content_block", origin.content_block)]:
            if number is not None and number < 0:
                checker.add(where + name, f"{where}{name} is below zero; copy it from goodall timeline --json.")
    checker.mistake_text(record.text)
    if record.postmortem_summary is not None:
        checker.prose("postmortem_summary", "The postmortem summary", record.postmortem_summary)


def _validate_agent_briefing(checker: "_Checker", record: AgentBriefing) -> None:
    checker.timestamp("written_at", record.written_at)
    # The path the person chose stays on this Mac with the rest of the
    # briefing, so only a secret is refused in it, not an email address.
    if checker.secret_free("written_to", record.written_to) and not record.written_to.startswith("/"):
        checker.add(
            "written_to",
            "written_to must be the full path of the file the briefing was written to, starting with /; correct it.",
        )
    for work_block_id in record.work_block_ids:
        checker.record_id("work_block_ids", work_block_id)
    if not record.quoted_mistakes:
        checker.add(
            "quoted_mistake",
            "An agent briefing quotes at least one marked mistake; add a [[quoted_mistake]] table for each.",
        )
    for table_number, quoted in enumerate(record.quoted_mistakes):
        where = f"quoted_mistake[{table_number}]."
        checker.record_id(where + "mistake_id", quoted.mistake_id)
        if not COMMIT_ID_PATTERN.fullmatch(quoted.version):
            checker.add(
                where + "version",
                f"{where}version is not a full git commit id; copy it from goodall mistake versions --json.",
            )
    checker.prose("text", "The briefing's text", record.text)


class _Checker:
    """Collects validation problems, one small rule per method.

    Every text value is first checked for an email address or a secret. If
    one is found, that is the only problem reported for the field: it is the
    one that matters, and the format rules would only add noise. A note's
    body is checked for secrets only (`note_body`, ADR 0031).
    """

    def __init__(self) -> None:
        self.problems: list[RecordProblem] = []

    def add(self, field: str, message: str) -> None:
        self.problems.append(RecordProblem(field, message))

    def publishable(self, field: str, value: str, where: str = "") -> bool:
        """Report an email address or secret in `value`; True if there is none."""
        if not self.secret_free(field, value, where):
            return False
        if EMAIL_PATTERN.search(value):
            self.add(
                field,
                f"{field}{where} looks like it contains an email address. Records are meant to be published, "
                "so remove it, or name the person by their contributor id.",
            )
            return False
        return True

    def secret_free(self, field: str, value: str, where: str = "") -> bool:
        """Report a secret in `value`; True if there is none. Secrets are refused everywhere (invariant 4)."""
        if looks_like_a_secret(value):
            self.add(
                field,
                f"{field}{where} looks like it contains a secret (an API key, token or private key). "
                "Remove it, and if it was real, revoke it in the service that issued it.",
            )
            return False
        return True

    def schema_version(self, schema_version: int) -> None:
        if schema_version > SCHEMA_VERSION:
            self.add(
                "schema_version",
                f"schema_version is {schema_version}, so this record was written by a newer goodall "
                f"(this one understands {SCHEMA_VERSION}); upgrade goodall.",
            )
        elif schema_version != SCHEMA_VERSION:
            self.add("schema_version", f"schema_version is {schema_version}; it must be {SCHEMA_VERSION}.")

    def record_id(self, field: str, value: str) -> None:
        if not self.publishable(field, value):
            return
        if not RECORD_ID_PATTERN.fullmatch(value):
            self.add(
                field,
                f"{field} is not a record id; it should look like {EXAMPLE_RECORD_ID} "
                "(UTC time, contributor id, eight random characters).",
            )

    def optional_record_id(self, field: str, value: str | None) -> None:
        if value is not None:
            self.record_id(field, value)

    def identifier(self, field: str, value: str, known_values: Collection[str] | None, where_listed: str) -> None:
        if not self.publishable(field, value):
            return
        if len(value) > IDENTIFIER_MAXIMUM_LENGTH or not IDENTIFIER_PATTERN.fullmatch(value):
            self.add(
                field,
                f"{field} must be lowercase letters, digits and hyphens, at most {IDENTIFIER_MAXIMUM_LENGTH} "
                "characters, like ada-lovelace; use the id from eval.toml.",
            )
            return
        if known_values is not None and value not in known_values:
            self.add(field, f"{field} {value!r} is not in {where_listed}; use one listed there, or add it there first.")

    def one_of(self, field: str, value: str, allowed_values: tuple[str, ...]) -> None:
        if value not in allowed_values:
            self.add(field, f"{field} must be one of {', '.join(allowed_values)}; choose the one that fits.")

    def timestamp(self, field: str, value: datetime) -> bool:
        """Report a timestamp with no time zone or with fractions of a second."""
        if value.utcoffset() is None:
            self.add(field, f"{field} has no time zone; give it in UTC, like {EXAMPLE_TIMESTAMP}.")
            return False
        if value.microsecond != 0:
            self.add(field, f"{field} has fractions of a second; records keep whole seconds, so drop them.")
            return False
        return True

    def claude_session(self, field: str, value: str) -> None:
        if not self.publishable(field, value):
            return
        if not CLAUDE_SESSION_ID_PATTERN.fullmatch(value):
            self.add(
                field,
                f"{field} must hold a Claude Code session id, a lowercase UUID like "
                "0f6c1d2e-3a4b-4c5d-8e9f-a0b1c2d3e4f5; copy it from the transcript's file name.",
            )

    def antigravity_conversation(self, field: str, value: str) -> None:
        if not self.publishable(field, value):
            return
        if not CLAUDE_SESSION_ID_PATTERN.fullmatch(value):
            self.add(
                field,
                f"{field} must hold an Antigravity conversation id, a lowercase UUID like "
                "1e0d7dfc-3e57-4071-a268-b61dedefea2e; copy it from the conversation's folder name in brain/.",
            )

    def codex_thread(self, field: str, value: str) -> None:
        if not self.publishable(field, value):
            return
        if not CLAUDE_SESSION_ID_PATTERN.fullmatch(value):
            self.add(
                field,
                f"{field} must hold a Codex thread id, a lowercase UUID like "
                "019ae5b2-7c41-7d83-9f0a-3b1c2d4e5f60; copy it from the end of the thread's rollout file name.",
            )

    def required_text(self, field: str, value: str) -> None:
        if not self.publishable(field, value):
            return
        if value.strip() == "":
            self.add(field, f"{field} is empty; fill it in.")

    def mistake_text(self, text: str) -> None:
        """Check a marked mistake's prose as a note's is checked, and that it never holds POSTMORTEM_HEADING.

        The heading is where the file divides the prose from the postmortem
        summary, so prose holding it would come back split in two.
        """
        if not self.prose("text", "The text", text):
            return
        for line in text.split("\n"):
            if line.strip() == POSTMORTEM_HEADING:
                self.add(
                    "text",
                    f"The text has a line that reads {POSTMORTEM_HEADING}, which goodall keeps for the postmortem "
                    "summary; reword that line, and give the summary with --postmortem-summary.",
                )
                return

    def prose(self, field: str, name: str, text: str) -> bool:
        """Check a person's prose in a marked mistake: not empty, and no secret on any line. True if it passes.

        An email address is allowed, as in a note's prose (ADR 0031): a
        marked mistake stays out of exports until redaction (ADR 0039).
        """
        if text.strip() == "":
            self.add(field, f"{name} is empty; write it, or leave it out.")
            return False
        line_number = 0
        for line in text.split("\n"):
            line_number += 1
            if looks_like_a_secret(line):
                self.add(
                    field,
                    f"{name} looks like it contains a secret (an API key, token or private key) on line "
                    f"{line_number}. Remove it, and if it was real, revoke it in the service that issued it.",
                )
                return False
        return True

    def note_body(self, body: str) -> None:
        """Check a note's prose: not empty, and no secret on any line.

        An email address is allowed here and only here (ADR 0031): the note
        is the person's own account, and the record repo stays on this Mac.
        A journal entry or intervention read as a note gets the same rule,
        since it is read as one. Only a note has a body.
        """
        if body.strip() == "":
            self.add("body", "body is empty; write what happened below the metadata header.")
            return
        # Check line by line so a problem can say where to look without
        # repeating what it found.
        line_number = 0
        for line in body.split("\n"):
            line_number += 1
            if not self.secret_free("body", line, where=f" line {line_number}"):
                return


# ---------------------------------------------------------------------------
# Reading work block records together with their fixes
# ---------------------------------------------------------------------------


def effective_workstreams(
    work_block_records: Iterable[WorkBlockRecord], work_block_fixes: Iterable[WorkBlockFix]
) -> dict[str, str]:
    """Return the workstream each work block counts towards, by work block id.

    The one place to ask: analysis, export and `goodall status` all use it.
    A work block counts towards the workstream in its own record unless a
    work block fix gives another; with several fixes, the one written last
    wins (ties, in the same second, go to the larger id, so the answer
    never depends on the order files were found). Every fix is still kept in
    the record repo. A fix that leaves the workstream alone, or names a work
    block not among `work_block_records`, changes nothing. The result can
    still be `unknown` (UNKNOWN_WORKSTREAM) for a work block nobody has
    fixed yet.
    """
    workstreams: dict[str, str] = {}
    for work_block in work_block_records:
        workstreams[work_block.id] = work_block.workstream
    latest_fix_by_work_block: dict[str, WorkBlockFix] = {}
    for fix in work_block_fixes:
        if fix.workstream is None or fix.work_block_id not in workstreams:
            continue
        latest = latest_fix_by_work_block.get(fix.work_block_id)
        if latest is None or (fix.written_at, fix.id) > (latest.written_at, latest.id):
            latest_fix_by_work_block[fix.work_block_id] = fix
    for work_block_id, fix in latest_fix_by_work_block.items():
        assert fix.workstream is not None
        workstreams[work_block_id] = fix.workstream
    return workstreams


# ---------------------------------------------------------------------------
# Timestamps and text
# ---------------------------------------------------------------------------

# A UTC timestamp in the one form records use: whole seconds and a Z.
TIMESTAMP_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
EXAMPLE_TIMESTAMP = "2026-11-16T09:30:00Z"


def _as_utc(moment: datetime) -> datetime:
    """Convert a time to UTC and drop fractions of a second.

    Whole seconds keep files readable and make render then parse give back an
    equal value. A time with no time zone is left alone so validation can
    report it, because guessing its zone would silently shift it.
    """
    moment = moment.replace(microsecond=0)
    if moment.utcoffset() is None:
        return moment
    return moment.astimezone(UTC)


def _format_timestamp(moment: datetime) -> str:
    """Write a UTC time as `2026-11-16T09:30:00Z`."""
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _tidy_body(body: str) -> str:
    """Drop blank lines at the start and end of a body.

    The file puts one blank line after the header and one newline at the end,
    and parsing strips them again, so a tidy body survives the round trip.
    """
    return body.replace("\r\n", "\n").strip("\n")

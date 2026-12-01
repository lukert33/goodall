# Record schemas

This page describes the files goodall and contributors write into an eval's
record repo: **work block records**, **journal entries**,
**interventions**, **work block fixes**, **deleted work blocks** and **teardowns**. These are goodall's own records,
the middle of the three
layers in ADR 0003. Raw records (transcripts, telemetry) are kept elsewhere,
byte for byte, and are not described here.

The code that builds, writes, reads and checks these files is
`src/goodall/records.py`. The six examples on this page are read by the
tests, so if this page and the code disagree, a test fails.

> **Provisional.** Every shape on this page is a first draft, chosen so that
> work can start, and is expected to change once real evals use it. Each file
> carries `schema_version` so a later goodall can recognize older files and
> read them (see [Older versions](#older-versions)). To change a shape: change
> the code and this page together, and raise `schema_version` if files
> already written would no longer read.

## Where records live

One file per record, so two contributors never edit the same file and git
never has to merge one.

```
<record repo>/
├── eval.toml
├── CONSTRUCT.md
├── .env.shared
├── work-blocks/
│   └── 20261116T090000Z-ada-lovelace-0a1b2c3d.json
├── journal/
│   └── 20261116T100500Z-ada-lovelace-7f3a9c2e.md
├── interventions/
│   └── 20261116T112013Z-ada-lovelace-1c2d3e4f.md
├── work-block-fixes/
│   └── 20261116T140210Z-ada-lovelace-5e6f7a8b.json
└── teardowns/
    └── 20261130T170000Z-ada-lovelace-3c4d5e6f.json
```

### File names

A file's name is its record's `id` plus `.json` or `.md`. An id has three
parts joined by hyphens:

| Part | Example | Why it is there |
| --- | --- | --- |
| UTC time, `YYYYMMDDTHHMMSSZ` | `20261116T090000Z` | First, and fixed-width, so a folder listing sorts records in time order. |
| Contributor id | `ada-lovelace` | Two contributors writing in the same second get different names. |
| Eight random hexadecimal characters | `0a1b2c3d` | The same contributor writing twice in one second (two terminals, two agents) gets different names. |

The time comes from `started_at` for a work block, `written_at` for a journal
entry and a work block fix, `removed_at` for a teardown, and `occurred_at` for an intervention, so an intervention written down
later still sorts where it happened.

The name is safe on macOS disks: it has no colon (Finder shows a colon as a
slash), no space, and nothing but lowercase letters, digits and hyphens apart
from the fixed `T` and `Z`, so two names cannot differ only by case on a
case-insensitive disk. The longest possible name is about 100 characters, well
under the 255-byte limit.

## Fields every record has

| Field | Required | Value |
| --- | --- | --- |
| `schema_version` | yes | `2` |
| `record_type` | yes | `work_block`, `journal_entry`, `intervention`, `work_block_fix`, `deleted_work_block` or `teardown`. Makes a file self-describing if it is moved out of its folder. |
| `id` | yes | The record id described above; the file name without its extension. |
| `contributor_id` | yes | The contributor id from the roster in `eval.toml`: lowercase letters, digits and hyphens, at most 64 characters. A contributor is always a person; agents are never contributors. |

Timestamps are always UTC, in whole seconds, written `2026-11-16T09:30:00Z`.
A reference to another record is that record's `id`, in a field named
`<thing>_id` (`work_block_id`); a list of references is named `<thing>_ids`.

## Work block record (JSON)

A logged stretch of one contributor's work on one workstream. It is data that
goodall writes, so it is JSON. Folder: `work-blocks/`.

| Field | Required | Value |
| --- | --- | --- |
| `workstream` | yes | One of the `workstreams` in `eval.toml`, or `unknown` when goodall could not tell which (only on a work block that ended `abnormal`; see [Work block fix](#work-block-fix-json)). No eval may name a real workstream `unknown`. |
| `started_at` | yes | When the work block started. |
| `ended_at` | no | When it ended; `null` while it is still running. |
| `end_state` | no | How it ended: `clean` (closed by `goodall stop`), `abnormal` (ended by something going wrong), or `inferred` (nobody closed it, so its end was taken from its last heartbeat). `null` while running. Set together with `ended_at`: both or neither. |
| `machine.hostname` | yes | The machine's name, as observed. |
| `machine.macos_version` | no | As observed, for example `26.1`; `null` on a system that is not macOS. |
| `machine.goodall_version` | yes | The goodall that wrote the record. |
| `machine.claude_code_version` | no | `null` if Claude Code was not found. |
| `claude_session_ids` | yes | The Claude Code session ids of the Claude sessions that fell inside the work block; `[]` if none. |
| `antigravity_conversation_ids` | no | The ids of the Antigravity conversations whose hooks left a heartbeat inside the work block ([antigravity-hooks.md](antigravity-hooks.md)). Left out when there were none. A conversation used without goodall's hooks is still copied, but not listed here. PROVISIONAL. |
| `telemetry` | no | Whether the work block's telemetry was captured: `captured` (telemetry requests were stored and goodall never found its receiver down), `incomplete` (requests were stored, but the receiver was down for part of the work block), or `missing` (no request was stored at all). Left out while running, and in records written before goodall captured telemetry, which say nothing either way. PROVISIONAL. |
| `account_mode` | no | The account mode the work block was recorded in, as local settings said when it started: `dedicated` (an eval account, with the prompt gate on) or `mixed` (a macOS user account the person also uses for other things, with the prompt gate off and ActivityWatch left out; ADR 0021). Left out only in records written before goodall recorded it, all of which were made in dedicated account mode, the only one there was. |
| `continues_work_block_id` | no | The `id` of the work block this one continues: the one that was paused, with `goodall pause`, when this one started (ADR 0021). The two may be on different workstreams. Left out when the work block continues none. The work block it names may since have been deleted (see "Deleted work block" below); the id then names that record. PROVISIONAL. |

The machine facts are observed, never configured (ADR 0009). There is no
billing field: goodall does not track billing.

`telemetry`, `account_mode`, `continues_work_block_id` and
`antigravity_conversation_ids` were added after records were already being
written. Each is optional and left out when it
has nothing to say, so files already written still read without a new
`schema_version`. A work block started after a pause carries both
`account_mode` and `continues_work_block_id`.

<!-- example: work_block -->
```json
{
  "schema_version": 2,
  "record_type": "work_block",
  "id": "20261116T090000Z-ada-lovelace-0a1b2c3d",
  "contributor_id": "ada-lovelace",
  "workstream": "research",
  "started_at": "2026-11-16T09:00:00Z",
  "ended_at": "2026-11-16T12:15:42Z",
  "end_state": "clean",
  "machine": {
    "hostname": "eval-mac-01",
    "macos_version": "26.1",
    "goodall_version": "0.0.1",
    "claude_code_version": "2.3.4"
  },
  "claude_session_ids": [
    "0f6c1d2e-3a4b-4c5d-8e9f-a0b1c2d3e4f5",
    "5b8e2a71-9c04-4d3f-b6a2-17e0c9d4f8a3"
  ],
  "telemetry": "captured",
  "account_mode": "dedicated"
}
```

## Work block fix (JSON)

A corrected value for one work block. Records are never rewritten (ADR 0003),
so when a work block record is wrong, or says its workstream is `unknown`,
the correction is a new record beside it, written by
`goodall fixblock <work block id> --workstream NAME` (ADR 0014). Folder:
`work-block-fixes/`.

| Field | Required | Value |
| --- | --- | --- |
| `written_at` | yes | When the fix was made. |
| `work_block_id` | yes | The id of the work block it fixes. |
| `workstream` | no | The workstream the work block was really for: one of the `workstreams` in `eval.toml`, never `unknown`. `null` when this fix leaves the workstream alone. |

`contributor_id` is who made the fix, which need not be whose work block it is.
Each value a fix can correct is an optional field named as in the work block
record; at least one must be set. `workstream` is the only one today; another
would be added as another optional field, so files already written keep
their meaning.

A work block may have several fixes. Each is kept, and the one with the
latest `written_at` wins (ties go to the larger `id`). Code that needs the
workstream a work block counts towards asks `effective_workstreams` in
`records.py` rather than reading `workstream` from the work block record.

<!-- example: work_block_fix -->
```json
{
  "schema_version": 2,
  "record_type": "work_block_fix",
  "id": "20261116T140210Z-ada-lovelace-5e6f7a8b",
  "contributor_id": "ada-lovelace",
  "written_at": "2026-11-16T14:02:10Z",
  "work_block_id": "20261116T090000Z-ada-lovelace-0a1b2c3d",
  "workstream": "research"
}
```

## Deleted work block (JSON)

What is left of a work block whose captured data a person deleted with
`goodall delete <work block id> --delete-captured-data` (ADR 0021). It
replaces the work block record, in the same file in `work-blocks/` and with
the same `id`, so journal entries and interventions that name the work block
still name something. It says only that a work block was deleted at the
person's request, and when: the work block's times, workstream, machine
facts, Claude sessions, account mode and the work block it continued are
dropped. A work block that named it in `continues_work_block_id` is left as it
is, and that id now names the deleted work block. This is the one time
goodall replaces a record. The replacement is committed and git history is
left alone, so the work block record stays in the repository's history and
the fact of the deletion stays honest.

| Field | Required | Value |
| --- | --- | --- |
| `deleted_at` | yes | When the captured data was deleted. |
| `other_work_block_ids_that_lost_transcripts` | yes | The ids of other work blocks that lost a transcript with this one, `[]` if none. A transcript is deleted whole, and one agent session can have records inside several work blocks. |

`contributor_id` is who asked for the deletion. The work block fixes of a
deleted work block are removed in the same commit, because each one names
the workstream the record no longer gives. Code that reads `work-blocks/`
asks `records.json_record_type` first and passes over a deleted work block:
the Scout export and the timeline leave it out without a warning, and
`goodall timeline` and `goodall fixblock`, given its id, say that the work
block was deleted.

<!-- example: deleted_work_block -->
```json
{
  "schema_version": 2,
  "record_type": "deleted_work_block",
  "id": "20261116T090000Z-ada-lovelace-0a1b2c3d",
  "contributor_id": "ada-lovelace",
  "deleted_at": "2026-11-17T08:12:30Z",
  "other_work_block_ids_that_lost_transcripts": [
    "20261116T140000Z-ada-lovelace-9e8d7c6b"
  ]
}
```

## Teardown (JSON)

What `goodall teardown --remove-setup` removed when an eval was wound down
in one macOS user account, and when. Teardown removes only what goodall
installed or added (its hooks, its local settings and env file, and, from
an administrator account, what the administrator install staged); it never
touches the record repo or the log directory, and writes this record into
the record repo as its last step. A run that removes nothing writes none.

| Field | Required | Value |
| --- | --- | --- |
| `removed_at` | yes | When teardown ran. |
| `removed` | yes | What this run removed, in the order it removed them: names from the list below. |
| `left_in_place` | yes | What it found and did not remove, `[]` if nothing: the administrator install's files when teardown ran in an account that is not an administrator, and `installed_goodall` and `menu_bar_icon_application` unless the administrator asked for them. |

The names are `activitywatch_agent`, `claude_code_hooks`, `antigravity_hooks`,
`first_sign_in_marker`, `env_file`, `local_settings`, `first_run_agent`,
`menu_bar_icon_agent`, `paths_entry`, `staged_answers`, `first_run_script`,
`staging_folder`, `installed_goodall` and `menu_bar_icon_application`. A
teardown holds no path, because a path names the macOS user account.
`contributor_id` is the contributor whose account teardown ran in.

<!-- example: teardown -->
```json
{
  "schema_version": 2,
  "record_type": "teardown",
  "id": "20261130T170000Z-ada-lovelace-3c4d5e6f",
  "contributor_id": "ada-lovelace",
  "removed_at": "2026-11-30T17:00:00Z",
  "removed": [
    "claude_code_hooks",
    "antigravity_hooks",
    "first_sign_in_marker",
    "env_file",
    "local_settings"
  ],
  "left_in_place": [
    "first_run_agent",
    "menu_bar_icon_agent",
    "paths_entry",
    "staged_answers",
    "first_run_script",
    "staging_folder"
  ]
}
```

## Journal entry (Markdown)

A contributor's written note about what was decided or done, and by whom.
Folder: `journal/`. The file is a metadata header followed by the entry in
Markdown. It is the person's own testimony, so `goodall journal` refuses to
run from inside Claude Code (an agent's work is in its transcript).

| Field | Required | Value |
| --- | --- | --- |
| `written_at` | yes | When the entry was written. |
| `work_block_id` | no | The id of the work block it belongs to. Left out when written outside one. |
| body | yes | Everything after the header: the entry itself, in Markdown. Must not be empty. |

<!-- example: journal_entry -->
````markdown
+++
schema_version = 2
record_type = "journal_entry"
id = "20261116T100500Z-ada-lovelace-7f3a9c2e"
contributor_id = "ada-lovelace"
written_at = 2026-11-16T10:05:00Z
work_block_id = "20261116T090000Z-ada-lovelace-0a1b2c3d"
+++

# Chose Postgres over SQLite

The agent proposed Postgres for the job queue. I agreed after reading its
comparison, because two workers will write at once.

Decided by me; the comparison was written by the agent.
````

## Intervention (Markdown)

A moment when a person overrode, corrected, redirected or rescued an agent,
or had to act because the agent could not. Folder: `interventions/`.
Like a journal entry it is the person's own testimony, so `goodall intervene`
refuses to run from inside Claude Code.

| Field | Required | Value |
| --- | --- | --- |
| `occurred_at` | yes | When it happened. |
| `written_at` | yes | When it was written down; not before `occurred_at`. |
| `work_block_id` | no | The id of the work block it happened in. |
| `claude_session_id` | no | The Claude Code session id of the Claude session it happened in, a UUID. |
| `category` | yes | One of the `intervention_categories` in `eval.toml`. The defaults are `policy-mandated`, `infrastructure`, `agent-limitation` and `freely-delegable`. |
| `decision` | yes | What the person decided: `approve`, `modify`, `reject`, `escalate` or `terminate` (see below). |
| `interrupted` | no | Set only when the person cut the agent short: what the agent was doing, `generate` (writing its reply), `tool_call` (running a tool) or `between_turns`. |
| `question_outcome` | no | Set only when the intervention was the person answering a question the agent asked: `accepted` (answered), `declined` (refused to answer) or `cancelled` (dismissed it). |
| body | yes | What happened and why, in Markdown. Must not be empty. |

Choosing a `decision` (these are Inspect's approval decisions, read for a
person working beside an agent):

| Decision | Use it when the person… |
| --- | --- |
| `approve` | reviewed what the agent was about to do and let it go ahead, where the review itself is worth recording (for example a check that policy requires). |
| `modify` | changed what the agent did or was about to do: corrected or redirected it. |
| `reject` | refused one action, and the agent carried on otherwise. |
| `escalate` | took a step over because the agent could not do it, or handed it to someone else. |
| `terminate` | stopped the agent's work on the task altogether. |

<!-- example: intervention -->
````markdown
+++
schema_version = 2
record_type = "intervention"
id = "20261116T112013Z-ada-lovelace-1c2d3e4f"
contributor_id = "ada-lovelace"
occurred_at = 2026-11-16T11:20:13Z
written_at = 2026-11-16T11:24:00Z
work_block_id = "20261116T090000Z-ada-lovelace-0a1b2c3d"
claude_session_id = "5b8e2a71-9c04-4d3f-b6a2-17e0c9d4f8a3"
category = "agent-limitation"
decision = "modify"
interrupted = "tool_call"
+++

The agent tried to make a failing test pass by deleting its assertion.
I stopped it mid-edit and told it to fix the date parsing instead.
````

## The metadata header: TOML between `+++` lines

Journal entries and interventions start with a header of fields written in
TOML, between two lines holding only `+++`. Everything after the second `+++`
is the body.

Why TOML rather than the more common YAML between `---` lines:

- Python's standard library reads TOML (`tomllib`) but not YAML. Goodall
  adds no dependency for this, and the code that reads records stays safe to
  run from a hook (ADR 0005).
- The eval config and local settings are already TOML, so a contributor
  learns one syntax.
- TOML has a native timestamp, so `written_at = 2026-11-16T10:05:00Z` is read
  as a time, not as text.
- `+++` is the usual marker for a TOML header (Hugo and other static site
  tools use it), so editors and site generators recognize it.

The cost: some Markdown tools show a TOML header as text instead of hiding
it, and the standard library cannot write TOML. Goodall therefore has a
writer of its own, in `records.py`, that covers only what headers hold: whole
numbers, text and UTC timestamps. A field with no value is left out of the
header, because TOML has no `null`.

## What never goes in a record

Records are meant to be publishable after redaction, so:

- **No email addresses.** People are named by contributor id; display names
  live in the roster in `eval.toml`.
- **No secrets and no secret references.** Values that look like an API key,
  token or private key are refused, and the problem message never repeats
  them.
- **No billing.** Goodall does not track billing.

Validation checks every field, and every line of a body, for email addresses
and common secret shapes. This is a safety net, not a guarantee: the hostname
in a work block record, for instance, may still name a person and may need
redacting before publication.

## Mapping to Inspect events

Field values are borrowed from Inspect's event types so that an export can
map goodall's records to Inspect events without translation tables. Goodall
does not import Inspect. Checked against the `inspect_ai` source
(`src/inspect_ai/event/`, main branch, commit `bf036e4`) on 2026-11-16.

| goodall record and field | Inspect event and field | Notes |
| --- | --- | --- |
| **Work block record** | `SpanBeginEvent` + `SpanEndEvent` | A work block is a span: a named stretch that other events fall inside. |
| `id` | `SpanBeginEvent.id`, `SpanEndEvent.id` | |
| `record_type` | `SpanBeginEvent.type` = `"work_block"` | |
| `workstream` | `SpanBeginEvent.name` | |
| `started_at` | `SpanBeginEvent.timestamp` | |
| `ended_at` | `SpanEndEvent.timestamp` | No `SpanEndEvent` while the work block is running. |
| `end_state`, `contributor_id`, `machine`, `claude_session_ids`, `telemetry`, `account_mode`, `continues_work_block_id` | `metadata` | Inspect has no field for these. `claude_session_ids` says which transcripts (Inspect samples) the span covers. |
| **Journal entry** | `InfoEvent` | |
| `record_type` | `InfoEvent.source` = `"goodall/journal_entry"` | |
| `written_at` | `InfoEvent.timestamp` | |
| body | `InfoEvent.data` | |
| `work_block_id` | `span_id` | |
| `id`, `contributor_id` | `metadata` | |
| **Intervention** | `ApprovalEvent`, plus `InterruptEvent` when `interrupted` is set, plus `InputEvent` when `question_outcome` is set | |
| `decision` | `ApprovalEvent.decision` | Same five values. |
| `contributor_id` | `ApprovalEvent.approver` | |
| body | `ApprovalEvent.explanation` | |
| `occurred_at` | `timestamp` of each event | |
| `interrupted` | `InterruptEvent.interrupted` | Same three values. `InterruptEvent.source` is `"user_cancel"`. |
| `question_outcome` | `InputEvent.outcome` | Same three values. |
| `work_block_id` | `span_id` | |
| `claude_session_id` | the sample the events belong to | Picks which transcript the events are added to. |
| `id`, `category`, `written_at` | `metadata` | |

A work block fix has no Inspect event of its own: an export applies it
first, giving the work block's `SpanBeginEvent.name` from
`effective_workstreams`, and may keep the fix's id in `metadata`.

Gaps an export will have to decide: `ApprovalEvent` requires the tool call
being approved (`call`) and the model's `message`, which goodall does not
record (an intervention need not be about a tool call), and `InputEvent`
requires the input text (`input`, `input_ansi`), for which the body is the
nearest thing goodall has.

## Problems and how they are reported

Reading a file never stops with an error. `parse_work_block_record`,
`parse_journal_entry`, `parse_intervention` and `parse_work_block_fix` return the record (when one
could be built) and a list of problems; `validate_record` returns a list of
problems, and can also check the contributor, workstream and category
against the eval config. Each problem names the field and says what to
change, for example:

- `contributor_id is missing; add it.`
- `decision must be one of approve, modify, reject, escalate, terminate; choose the one that fits.`
- `contributer is not a field of this record; remove it or correct its spelling.`
- `schema_version is 3, so this record was written by a newer goodall (this one understands 2); upgrade goodall.`

## Older versions

A record file is kept for good, and goodall cannot rebuild it, so a file is
never rewritten into a newer shape (ADR 0028). Each reader accepts every
older `schema_version` and converts what it read, in memory, to the current
shape before checking it; the file keeps the shape it was written in.
`upgrade_to_current_schema` in `records.py` does the converting.

Version 1 named references to other records without `_id`. Version 2 renamed
them, and changed nothing else:

| Version 1 | Version 2 | In |
| --- | --- | --- |
| `contributor` | `contributor_id` | every record |
| `work_block` | `work_block_id` | work block fix, journal entry, intervention |
| `continues_work_block` | `continues_work_block_id` | work block record |
| `claude_sessions` | `claude_session_ids` | work block record |
| `claude_session` | `claude_session_id` | intervention |
| `other_work_blocks_lost_transcripts` | `other_work_block_ids_that_lost_transcripts` | deleted work block |

A version 2 file that uses a version 1 name has that key reported, as any unknown key
is.

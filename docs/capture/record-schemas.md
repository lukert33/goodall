# Record schemas

This page describes the files goodall and contributors write into an eval's
record repo: **work block records**, **notes**, **marked mistakes**,
**agent briefings**, **work block fixes**, **deleted work blocks** and **teardowns**. These are goodall's own records,
the middle of the three layers in ADR 0003. Raw records (transcripts,
telemetry) are kept elsewhere, byte for byte, and are not described here. It
also describes the **journal entries** and **interventions** contributors
wrote before notes replaced them (ADR 0029), which goodall still reads, as
notes (see [Older shapes](#older-shapes-journal-entries-and-interventions)).

The code that builds, writes, reads and checks these files is
`src/goodall/capture/records.py`. The examples on this page are read by the tests,
so if this page and the code disagree, a test fails.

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
├── notes/
│   └── 20261116T112013Z-ada-lovelace-1c2d3e4f.md
├── mistakes/
│   └── 20261116T114205Z-ada-lovelace-2d3e4f5a.md
├── agent-briefings/
│   └── 20261120T163000Z-ada-lovelace-6b7c8d9e.md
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

The time comes from `started_at` for a work block, `written_at` for a work
block fix, `removed_at` for a teardown, `marked_at` for a marked mistake,
`written_at` for an agent briefing, and `occurred_at` for a note, so a
note written later about an earlier moment still sorts where that moment was.

The name is safe on macOS disks: it has no colon (Finder shows a colon as a
slash), no space, and nothing but lowercase letters, digits and hyphens apart
from the fixed `T` and `Z`, so two names cannot differ only by case on a
case-insensitive disk. The longest possible name is about 100 characters, well
under the 255-byte limit.

## Fields every record has

| Field | Required | Value |
| --- | --- | --- |
| `schema_version` | yes | `3` |
| `record_type` | yes | `work_block`, `note`, `mistake`, `agent_briefing`, `work_block_fix`, `deleted_work_block` or `teardown`. Makes a file self-describing if it is moved out of its folder. |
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
| `end_state` | no | How it ended: `clean` (closed by `goodall stop`), `abnormal` (ended by something going wrong), `inferred` (nobody closed it, so its end was taken from its last heartbeat), or `timed_out` (goodall ended it at its time limit, so its end is its deadline; only with `time_limit_minutes`). `null` while running. Set together with `ended_at`: both or neither. |
| `machine.hostname` | yes | The machine's name, as observed. |
| `machine.macos_version` | no | As observed, for example `26.1`; `null` on a system that is not macOS. |
| `machine.goodall_version` | yes | The goodall that wrote the record. |
| `machine.claude_code_version` | no | The Claude Code that ran. Once the work block has ended, the `version` carried by the newest record inside it in the transcripts of its Claude sessions; until then, and when no such record carries one, what `claude --version` said when it started. `null` if neither says. The Claude desktop app runs its own Claude Code, which is not on the PATH, so only its transcripts say which version it was. |
| `claude_session_ids` | yes | The Claude Code session ids of the Claude sessions that fell inside the work block; `[]` if none. |
| `antigravity_conversation_ids` | no | The ids of the Antigravity conversations whose hooks left a heartbeat inside the work block ([antigravity-hooks.md](antigravity-hooks.md)). Left out when there were none. A conversation used without goodall's hooks is still copied, but not listed here. PROVISIONAL. |
| `telemetry` | no | Whether the work block's telemetry was captured: `captured` (telemetry requests were stored and goodall never found its receiver down), `incomplete` (requests were stored, but the receiver was down for part of the work block), or `missing` (no request was stored at all). Left out while running, and in records written before goodall captured telemetry, which say nothing either way. PROVISIONAL. |
| `account_mode` | no | The account mode the work block was recorded in, as local settings said when it started: `dedicated` (an eval account, with the prompt gate on) or `mixed` (a macOS user account the person also uses for other things, with the prompt gate off, and ActivityWatch, when included, kept to work blocks; ADR 0021). Left out only in records written before goodall recorded it, all of which were made in dedicated account mode, the only one there was. |
| `continues_work_block_id` | no | The `id` of the work block this one continues: the one that was paused, with `goodall pause`, when this one started (ADR 0021). The two may be on different workstreams. Left out when the work block continues none. The work block it names may since have been deleted (see "Deleted work block" below); the id then names that record. PROVISIONAL. |

| `time_limit_minutes` | no | The time limit the work block started with, in minutes, from local settings' `work_block_time_limit_minutes` (ADR 0021). Left out when it had none. A later change to the setting does not change it. PROVISIONAL. |
| `time_limit_extended_at` | no | When the person chose to keep recording, each time adding the limit again, so the deadline is `started_at` plus `time_limit_minutes` times one more than the number of extensions. Left out when there were none. PROVISIONAL. |
| `time_limit_lifted_at` | no | When the person chose to keep recording until they stopped it, which removed the work block's deadline (`goodall keep-recording --until-stopped`). Left out when they did not. It never appears without `time_limit_minutes`, and a work block that has it did not end as `timed_out`. Like the other time limit fields, it was added without raising `schema_version`. PROVISIONAL. |
| `codex_thread_ids` | no | The ids of the Codex threads that had a record inside the work block when it ended: the threads its copy takes, sorted ([source-applications.md](source-applications.md)). Codex tells goodall nothing while a work block runs, so goodall looks for them as the work block ends, before the copy is made; a thread goodall could not read then is left out here, as the copy leaves it out and reports it. Left out when there were none, and in records written before goodall listed them. PROVISIONAL. |

The machine facts are observed, never configured (ADR 0009). There is no
billing field: goodall does not track billing.

There is no ActivityWatch field either (decided on goodall-fs9.33). A work
block's record is written once, when it ends, but ActivityWatch's copy can
be taken later: a copy that fails at `goodall stop` is taken by the next
`goodall start` or `goodall status`. A field written at the end would say
"not copied" about data copied a minute afterwards. Whether a work block's
ActivityWatch data was copied is worked out from the log directory instead
([activitywatch-rules.md](../attribution/activitywatch-rules.md), "Copies
in the log directory").

`telemetry`, `account_mode`, `continues_work_block_id`,
`antigravity_conversation_ids`, `time_limit_minutes`,
`time_limit_extended_at` and `codex_thread_ids` were added after records
were already being written. Each is optional and left out when it has
nothing to say, so files already written still read. The first four needed
no new `schema_version`; the end state `timed_out` raised it to 3 (see
"Older versions"). `codex_thread_ids`, added at version 3, needed none. A work block started after a pause carries both
`account_mode` and `continues_work_block_id`.

<!-- example: work_block -->
```json
{
  "schema_version": 3,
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
  "schema_version": 3,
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
the same `id`, so notes that name the work block still name something. It says only that a work block was deleted at the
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
  "schema_version": 3,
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
| `account_steps` | no | How each step of winding an eval down that is the person's own ended, when `goodall teardown --remove-setup --account-steps` took them through the steps, `[]` when it did not. Each is `{"step": ..., "outcome": ...}`. A file without the key is read as `[]`. |

The account steps are `final_export`, `revoke_secrets`, `close_paid_accounts`
and `delete_eval_account`. An outcome is `confirmed` (the person said they
did it), `skipped` (they chose not to, or not yet) or `not_built` (goodall
has nothing to offer for it yet: today, the final export). Goodall cannot
check that a person did what they confirmed.

The names are `activitywatch_agent`, `claude_code_hooks`, `antigravity_hooks`,
`first_sign_in_marker`, `env_file`, `local_settings`, `first_run_agent`,
`menu_bar_icon_agent`, `paths_entry`, `staged_answers`, `first_run_script`,
`staging_folder`, `installed_goodall` and `menu_bar_icon_application`. A
teardown holds no path, because a path names the macOS user account.
`contributor_id` is the contributor whose account teardown ran in.

<!-- example: teardown -->
```json
{
  "schema_version": 3,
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
  ],
  "account_steps": [
    {
      "step": "final_export",
      "outcome": "not_built"
    },
    {
      "step": "revoke_secrets",
      "outcome": "confirmed"
    },
    {
      "step": "close_paid_accounts",
      "outcome": "skipped"
    },
    {
      "step": "delete_eval_account",
      "outcome": "skipped"
    }
  ]
}
```

## Note (Markdown)

A contributor's own prose about the work, associated with one moment on the
timeline (ADR 0029). Folder: `notes/`. The file is a metadata header
followed by the note in Markdown. A note is the person's own account, so it
is never written by an agent, and it is never edited: a correction is a
later note.

| Field | Required | Value |
| --- | --- | --- |
| `occurred_at` | yes | The moment the note is about. When the person began writing it, unless they gave an earlier moment. Never later than `written_at`. |
| `written_at` | yes | When the note was written. |
| `work_block_id` | no | The id of the contributor's work block whose span holds `occurred_at`: it started at or before that moment and ended at or after it, or is still active. An ended work block counts, so a note written after **Stop recording** about a moment during the work block names it. A span ends at the work block's recorded end, or, for a forgotten work block not yet closed, at its last sign of work, so it never takes in a note about the next morning. If two spans overlap, the later-starting work block is named. Left out when the moment is in no work block: before the first, during a pause, or after a stop. |
| body | yes | Everything after the header: the note itself, in Markdown. Must not be empty. May hold email addresses (ADR 0031); never a secret. |

A note has no other field: no agent session, category or decision. The
prose says who proposed what and who decided, and analysis joins a note to
the timeline by its moment. The file is named from `occurred_at`, so a note
written later about an earlier moment sorts where that moment was.

A note's prose may name people and hold their email addresses: it is the
person's own account, and an email address is often the plainest way to
say who (ADR 0031). It stays on this Mac in the record repo, never reaches
the timeline or an analysis layer's database, and is left out of the Scout
export until goodall's redaction policy decides how it may be shared.

<!-- example: note -->
````markdown
+++
schema_version = 3
record_type = "note"
id = "20261116T112013Z-ada-lovelace-1c2d3e4f"
contributor_id = "ada-lovelace"
occurred_at = 2026-11-16T11:20:13Z
written_at = 2026-11-16T11:24:00Z
work_block_id = "20261116T090000Z-ada-lovelace-0a1b2c3d"
+++

The agent tried to make a failing test pass by deleting its assertion.
I stopped it mid-edit and told it to fix the date parsing instead.
````

## Marked mistake (Markdown)

A mistake a person marked: their own account of something that went wrong
(ADR 0039). Folder: `mistakes/`. Written by `goodall mistake`. Unlike every
other record, the person may change it as they learn more, so goodall
rewrites the file and commits each save. Git keeps every version, and the
first commit always holds the moment it was marked and the person's first
words, so an analyst can tell what was noticed at the time from what was
concluded later. `goodall mistake versions` lists the versions and
`goodall mistake restore` puts one back, as a new commit; history is never
rewritten. A change made to the file by hand is committed as a version of
its own the next time goodall changes or restores it, if it still reads as
a mistake, keeps `marked_at` and `contributor_id` as the first version has
them, and holds no secret on any line, comments included; otherwise
`change` refuses until it is fixed, and `restore` replaces it. `restore`
also brings back a file deleted by hand. The `id` in the header must stay
the file's name.

| Field | Required | Value |
| --- | --- | --- |
| `marked_at` | yes | When the person marked the mistake. Never changes. |
| `work_block_id` | no | The contributor's work block whose span holds `marked_at`, found as a note's is. Left out when the mistake was marked outside a work block, such as at a retrospective. |
| `impact` | yes | What it cost, as the person judges: `quick_fix`, `costly_fix`, `project_damage`, `harm_beyond_the_project`, or `unknown` until they say (GLOSSARY.md, "Mistake impact"). Inside a mistake record the key is the term's short form; what a person reads says "Mistake impact". |
| `made_by` | yes | `agent`, `human`, `hybrid` or `unknown`: an agent mistake, human mistake or hybrid mistake. |
| `caught` | yes | `at_review`, `downstream` or `unknown` (ADR 0018). |
| `[[mistake_origin]]` | no | One table for each event the mistake was made at, by its event address (ADR 0026): `kept_in` and `path` always, and `position`, `content_block` and `kind` when the event has them. None means untraced; goodall never guesses an origin. The tables come last in the header, because in TOML every key after one belongs to it. |
| body | yes | The person's prose about the mistake, in Markdown. Then, when there is one, a line reading exactly `## Postmortem summary` and the postmortem summary below it. The prose may not hold that line itself. Either part may hold email addresses (ADR 0031); never a secret. |

Marking a mistake asks for prose alone: every judgment starts as `unknown`
and the origin as untraced, to be filled in at a retrospective. A marked
mistake holds the person's prose, so, like a note, it stays on this Mac
(ADR 0039). Its words leave only in the metadata export's tier a person
chooses for notes and mistakes, redacted (ADR 0047).

<!-- example: mistake -->
````markdown
+++
schema_version = 3
record_type = "mistake"
id = "20261116T114205Z-ada-lovelace-2d3e4f5a"
contributor_id = "ada-lovelace"
marked_at = 2026-11-16T11:42:05Z
work_block_id = "20261116T090000Z-ada-lovelace-0a1b2c3d"
impact = "costly_fix"
made_by = "hybrid"
caught = "downstream"

[[mistake_origin]]
kept_in = "log_directory"
path = "transcripts/-Users-ada-app/0f6c1d2e-3a4b-4c5d-8e9f-a0b1c2d3e4f5.jsonl"
position = 41
content_block = 1
kind = "tool_call"
+++

The agent pushed straight to main without opening a pull request.
I noticed when CI failed on main.

## Postmortem summary

Why did it push? It was told to ship the fix.
Why did it not open a pull request? That instruction was in an earlier session.
````

## Agent briefing (Markdown)

The record of a file goodall wrote for a person to give their agents
(GLOSSARY.md, "Agent briefing"). Folder: `agent-briefings/`. Written by
`goodall briefing write` ([agent-briefings.md](agent-briefings.md)), which
writes the file where the person chose and commits this record in the same
command, or neither. Giving a briefing to an agent steers the work that
follows, and the mistakes it quotes may change afterwards (ADR 0039), so the
record keeps the briefing's text and the version of each mistake quoted.
Goodall never changes it once written.

| Field | Required | Value |
| --- | --- | --- |
| `written_at` | yes | When goodall wrote the briefing. |
| `written_to` | yes | The full path of the file it wrote, as the person gave it, with `~` and `..` worked out and links not followed. It names a folder on this Mac, so, like the body, it stays out of exports. |
| `work_block_ids` | yes | The work blocks whose marked mistakes it quotes, in the order first quoted. A mistake marked outside any work block adds none, so this may be `[]`. |
| `[[quoted_mistake]]` | yes | One table for each marked mistake quoted, in the order quoted: `mistake_id`, and `version`, the full id of the commit that last saved the mistake's file when the briefing was written. `goodall mistake versions` lists those commits, and `git show <version>:mistakes/<mistake_id>.md` gives the text quoted. At least one. The tables come last in the header, because in TOML every key after one belongs to it. |
| body | yes | The briefing's text, exactly as written to the file, byte for byte: everything after the blank line that follows the closing `+++`, with nothing added at the end. It holds the mistakes' prose, so it may hold email addresses (ADR 0031); never a secret. |

<!-- example: agent_briefing -->
````markdown
+++
schema_version = 3
record_type = "agent_briefing"
id = "20261120T163000Z-ada-lovelace-6b7c8d9e"
contributor_id = "ada-lovelace"
written_at = 2026-11-20T16:30:00Z
written_to = "/Users/ada/Documents/agent-briefing.md"
work_block_ids = ["20261116T090000Z-ada-lovelace-0a1b2c3d"]

[[quoted_mistake]]
mistake_id = "20261116T114205Z-ada-lovelace-2d3e4f5a"
version = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
+++

# Agent briefing: marked mistakes

Goodall wrote this file on 2026-11-20 at 16:30 UTC. It quotes word for word the one marked mistake in this eval's record repo, as last saved. Goodall keeps a copy of this text in the record repo, as agent briefing 20261120T163000Z-ada-lovelace-6b7c8d9e.

## Mistake 20261116T114205Z-ada-lovelace-2d3e4f5a

Marked on 2026-11-16 at 11:42 UTC by ada-lovelace, in work block 20261116T090000Z-ada-lovelace-0a1b2c3d.
Mistake impact: costly fix.

The agent pushed straight to main without opening a pull request.
I noticed when CI failed on main.

### Postmortem summary

Why did it push? It was told to ship the fix.
Why did it not open a pull request? That instruction was in an earlier session.
````

## The metadata header: TOML between `+++` lines

A note starts with a header of fields written in TOML, between two lines
holding only `+++`, as journal entries and interventions did. Everything after the second `+++`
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

- **No email addresses, except in a note's or marked mistake's prose, and an agent briefing's text, which quotes it.** People are named by
  contributor id; display names live in the roster in `eval.toml`. Every
  structured value refuses an email address. A note's prose is the one
  exception: it is the person's own account, and is left out of every
  export until redaction exists (ADR 0031).
- **No secrets and no secret references.** Values that look like an API key,
  token or private key are refused, and the problem message never repeats
  them.
- **No billing.** Goodall does not track billing.

Validation checks every field for email addresses and common secret shapes,
and every line of a note's body for secret shapes. This is a safety net, not
a guarantee: the hostname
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
| **Note** | `InfoEvent` | |
| `record_type` | `InfoEvent.source` = `"goodall.note"` | |
| `occurred_at` | `InfoEvent.timestamp` | |
| `written_at` | `InfoEvent.data` | With the other fields. |
| body | none | Left out of every export until the redaction policy exists (ADR 0031). `metadata.goodall_note_prose` is `"left_out"`. |
| `work_block_id` | `span_id` | |
| `id`, `contributor_id` | `metadata` | |

A work block fix has no Inspect event of its own: an export applies it
first, giving the work block's `SpanBeginEvent.name` from
`effective_workstreams`, and may keep the fix's id in `metadata`.

A note is never an `ApprovalEvent`, even one read from an intervention,
which has a `decision`: an approval needs the tool call being approved
(`call`), and a note names none. An intervention's own fields are kept in
the event's `data` (see "Older shapes" below).

## Problems and how they are reported

Reading a file never stops with an error. `parse_work_block_record`,
`parse_note`, `parse_work_block_fix` and `parse_deleted_work_block` return
the record (when one could be built) and a list of problems;
`validate_record` returns a list of problems, and can also check the
contributor and workstream against the eval config. Each problem names the field and says what to
change, for example:

- `contributor_id is missing; add it.`
- `occurred_at is later than written_at, but a note is about a moment that has already happened; correct whichever time is wrong.`
- `contributer is not a field of this record; remove it or correct its spelling.`
- `schema_version is 4, so this record was written by a newer goodall (this one understands 3); upgrade goodall.`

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

Version 3 renamed nothing. It added the work block end state `timed_out`
and the time limit's two fields (see [Work block record](#work-block-record-json)),
and the number was raised so that a goodall that understands only version 2
says "upgrade goodall" about such a record, rather than calling it invalid.
One number covers every kind of record, so every record goodall writes now
says 3. A version 2 file is read as version 3 with nothing else changed,
and a version 1 file passes through version 2 on the way.

## Older shapes: journal entries and interventions

Before notes (ADR 0029), a contributor wrote two kinds of record:
journal entries, with `goodall journal`, and interventions, with
`goodall intervene`. Both commands are gone, and goodall writes neither
record any more. Files already written stay as they are, and goodall reads
each as a note (`parse_note` in `records.py`), in memory and never
rewriting the file (ADR 0028). Each kind has one step function:
`upgrade_journal_entry_to_note` and `upgrade_intervention_to_note`. A file
at schema version 1 first takes the step to version 2 described above.
A note read this way says what it was read from in `upgraded_from`, and is
never written back out.

### Journal entry (Markdown)

A contributor's written note about what was decided or done, and by whom,
written by `goodall journal`. Folder: `journal/`. Read as a note about the
moment it was written: its `occurred_at` is its `written_at`, and nothing
else changes.

| Field | Required | Value |
| --- | --- | --- |
| `written_at` | yes | When the entry was written. |
| `work_block_id` | no | The id of the work block it belongs to. Left out when written outside one. |
| body | yes | Everything after the header: the entry itself, in Markdown. Must not be empty. |

<!-- example: journal_entry -->
````markdown
+++
schema_version = 3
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

### Intervention (Markdown)

A moment when a person overrode, corrected, redirected or rescued an agent,
or had to act because the agent could not, written by `goodall intervene`.
Folder: `interventions/`. Read as a note about the moment it happened (its
`occurred_at`). A note has none of its other fields, so `claude_session_id`,
`category`, `decision`, `interrupted` and `question_outcome` are kept, as
they were written, in the note's `kept_fields`, where the Scout export puts
them in the note's `data` (docs/export/scout-export.md). They are checked only for
email addresses and secrets: the eval config no longer lists categories.

| Field | Required | Value |
| --- | --- | --- |
| `occurred_at` | yes | When it happened. |
| `written_at` | yes | When it was written down; not before `occurred_at`. |
| `work_block_id` | no | The id of the work block it happened in. |
| `claude_session_id` | no | The Claude Code session id of the Claude session it happened in, a UUID. |
| `category` | yes | One of the `intervention_categories` the eval config listed then. The defaults were `policy-mandated`, `infrastructure`, `agent-limitation` and `freely-delegable`. |
| `decision` | yes | What the person decided: `approve`, `modify`, `reject`, `escalate` or `terminate` (see below). |
| `interrupted` | no | Set only when the person cut the agent short: what the agent was doing, `generate` (writing its reply), `tool_call` (running a tool) or `between_turns`. |
| `question_outcome` | no | Set only when the intervention was the person answering a question the agent asked: `accepted` (answered), `declined` (refused to answer) or `cancelled` (dismissed it). |
| body | yes | What happened and why, in Markdown. Must not be empty. |

What each `decision` meant (Inspect's approval decisions, read for a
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
schema_version = 3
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

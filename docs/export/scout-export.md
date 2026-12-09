# The Scout export, version 5

`goodall export scout` builds an Inspect Scout transcript database of one
eval. It is derived data (ADR 0003): every run deletes the last database
goodall built and builds a new one from the raw records and the record repo.
The mapping below is `EXPORT_RULES_VERSION` in
`src/goodall/export/scout_additions.py`; change both together and raise the version.
Version 2 renamed the metadata keys that name other records to end in `_id`
or `_ids` (`goodall_work_block` became `goodall_work_block_id`), matching the
record files, and so did the fields of the records copied into `data`.
Version 5 counts each entry of a Claude session kept under two project
folders once (see "A session kept under two project folders" below).
Before it, Scout's database kept whichever of the two files had changed
last, losing what only the other held, and goodall's events and counts came
from the file last by path, which need not have been the same one.
Version 4 leaves a note's prose out (ADR 0031). A note's prose may hold
email addresses and names, and no export carries it until the redaction
policy decides how it may (goodall-5rj.1), as window titles and page
addresses are already left out (ADR 0016). The note's event keeps its
moment, work block and ids, so an analyst still sees that a note was written
and when.

Version 3 exports notes (ADR 0029) in place of journal entries and
interventions, which are read as notes, and drops the intervention metadata.

`goodall export scout --redact` builds a second, redacted database, described
under "The redacted database" below. It does not change the mapping, so the
export's version stays 4; the redaction rules have a version of their own.

It needs the optional `scout` extra (inspect-ai and inspect-scout, see
DEPENDENCIES.md). Without it the command says how to install it, and nothing
else in goodall is affected.

## Where it goes

`<log directory>/exports/scout` unless `--output` names another folder; with
`--redact`, `<log directory>/exports/scout-redacted`.
goodall replaces only a folder holding its own `goodall-export.json`. Inside
the log directory it writes only in `exports/`: every other folder there
(`transcripts/`, `claude-config/`, `codex/`, `activitywatch/` and the rest)
holds records, and the log directory itself is refused too. Open it with
`scout view -T <folder>`, or from Python with
`inspect_scout.transcripts_from("<folder>")`.

The folder's `goodall-export.json` says what built it: the command, the
moment, `rules_versions`, the Inspect packages' versions, and
`redaction_policy_version`, which is `null` for an unredacted database.

## The redacted database

`goodall export scout --redact` builds the same database and replaces text
that matches redaction policy version 0 with placeholders such as
`[EMAIL_1]`, before anything is written. The rules, the person's term list
and the measured recall are in `redaction-rules.md`.

Version 0 matches patterns only. It misses names of people, companies and
projects that are not in the person's term list, and anything private that
only context reveals; it can miss a secret written in a shape it has no
pattern for. A redacted database is to be read before it is shared, like an
unredacted one.

- It is a separate folder. `--redact` builds only the redacted database,
  and reads the raw records and the record repo without changing them or
  the unredacted database.
- An export without `--redact` refuses to replace a redacted database, so a
  folder that held placeholders never comes to hold full text because the
  option was left off.
- Every transcript's metadata holds `goodall_redaction_policy_version`
  (`"0"`), beside the three rules versions, and `goodall-export.json` holds
  the same value.
- A note's prose is still left out (ADR 0031).
- Transcript ids, event ids, timestamps and goodall's metadata are kept, so
  the events are the same ones, in the same order, as in the unredacted
  database. Scout's importer gives its own events new ids on every import,
  so those differ between any two exports.
- The fixed words of Inspect's format, such as a message's role and an
  event's kind, are kept even when a term occurs inside them, so the
  redacted transcripts are ones Scout can read (`redaction-rules.md`).
- The command prints the number of replacements each rule made, and
  `--json` holds them under `redaction` (`null` when not redacting).

## What is in it

| Transcript | `source_type` | `transcript_id` | Holds |
|---|---|---|---|
| One per Claude session (or per part, when /clear split it) | `claude_code` | Scout's own | What Scout's `claude_code` importer made of `<log directory>/transcripts`, plus goodall's events and metadata below |
| One per work block | `goodall` | `goodall-work-block-<id>` | The work block and its notes, as info events; no messages |
| Records outside work blocks | `goodall` | `goodall-outside-work-blocks` | Notes with no recorded work block, and prompts the prompt gate refused in Claude sessions Scout made no transcript of; only when there are any |

## A session kept under two project folders

Claude Code sometimes keeps one session's transcript under two project
folders, as `transcripts/<folder A>/<session id>.jsonl` and
`transcripts/<folder B>/<session id>.jsonl`, probably when the session's
working folder moves. The two files often hold the same entries. The export
puts each entry in the database once, from the file first by path, by
human-action rule 0b (human-action-rules.md), the same rule the timeline
uses. It does this to the copy:

- **A copy that holds nothing new is left out.** When every entry the second
  file holds is in the first, Scout makes no transcript of it.
- **A partial copy keeps only what the first file lacks.** Its other
  entries are left out before Scout reads it, and what remains becomes a
  Scout transcript of its own. Scout names a transcript after its session,
  so this one's `transcript_id` is `<Scout's id>-in-<folder B>`. When the
  session has a `slug`, Scout's importer merges the two into one transcript
  instead, with its own "Context reset" info event between them.
- **Nothing it reads is changed.** The raw copies stay as they were. When
  lines have to be left out, Scout's importer reads a folder made for it
  in the account's own temporary folder, never in or beside the export, of
  links to the raw copies and copies
  of the partial ones without the left-out lines, and the folder is deleted
  before the database is written. `source_uri` names the raw copy each
  transcript was made from, which still holds every line.

goodall's events and metadata follow the same choice: a human action is
added once, from the file its entry is counted in, and the counts in the
metadata are of the session as a whole, each entry once, on every Scout
transcript of the session. A line with no `sessionId` or `uuid` of its own
is never matched with another, so a partial copy keeps it.

## Events goodall adds

Every added event has `goodall_actor_label` and other `goodall_` keys in its
metadata, and an id that stays the same from one export to the next.

| What | Inspect event | Notes |
|---|---|---|
| Tool call approved (`tool_call_approval_once`, `tool_call_approval_always`, `plan_approval`) | `ApprovalEvent`, decision `approve`, approver `human` | `call` is copied from Scout's tool event with the same id and placed just before it, in its span. When Scout kept no tool event, `call` has the tool's name and no arguments, and `goodall_tool_call_found` is false. |
| Tool call refused (`tool_call_rejection`, `permission_prompt_dismissal`) | `ApprovalEvent`, decision `reject` | `explanation` is what the person typed with the refusal, if anything. |
| Answer to the agent's question tool (`question_answer`) | `InputEvent`, outcome `accepted` | `input` and `input_ansi` are the answers, one per line. |
| Interruption | `InterruptEvent`, source `user_cancel` | Inspect has no value for a person pressing Escape; `user_cancel` is the nearest. |
| Every other human action, including `blocked_prompt` (refused by the prompt gate) | `InfoEvent`, source `goodall.human_action` | `data` holds the action's fields, as in human-action-rules.md. |
| Work block | `InfoEvent`, source `goodall.work_block` | At its start; `data.effective_workstream` applies any work block fix. Label `harness`. |
| Note | `InfoEvent`, source `goodall.note` | At `occurred_at`, the moment it is about. `data` holds the note's fields but not its prose: there is no `body` key, and `goodall_note_prose` in the metadata is `"left_out"` (ADR 0031). Not tied to a Claude session, and not an approval event: it names no tool call. Label `human`. |

A journal entry or an intervention written before notes existed is exported
as a note (`docs/capture/record-schemas.md`, "Older shapes"): a journal entry at the
moment it was written, an intervention at the moment it happened.
`goodall_upgraded_from` in the event's metadata says which it was, and is
empty for a note written as one. An intervention's `category`, `decision`,
`interrupted`, `question_outcome` and `claude_session_id` are in
`data.kept_fields`, as they were written.

Scout's own events carry no actor label: the importer does not keep which
transcript line each came from.

## Metadata for filtering

Each key is a column Scout can filter on, for example
`columns.goodall_work_block_id == "<id>"`. Lists are stored as JSON text, so
filter them with `like`, for example
`columns.goodall_work_block_ids.like('%"<id>"%')`.

| Key | On | Value |
|---|---|---|
| `goodall_eval` | all | The eval's name |
| `goodall_transcript_kind` | all | `claude_code`, `work_block` or `outside_work_blocks` |
| `goodall_claude_session_id` | all | The Claude session's id; empty on a `goodall` transcript |
| `goodall_work_block_id`, `goodall_work_block_ids` | all | The one work block, or empty when there are none or several; and the list of all |
| `goodall_workstream`, `goodall_workstreams` | all | The same, for effective workstreams |
| `goodall_contributor_id`, `goodall_contributor_ids` | all | The same, for contributors |
| `goodall_human_entries`, `goodall_ai_entries`, `goodall_harness_entries`, `goodall_unlabeled_entries` | Claude sessions | Entries of the session's own transcripts by actor label (actor-label-rules.md), each entry once |
| `goodall_human_actions`, `goodall_human_actions_by_kind`, `goodall_refused_prompts`, `goodall_unfamiliar_entries` | Claude sessions | Human actions from the session and its subagents, each entry once |
| `goodall_started_at`, `goodall_ended_at`, `goodall_end_state`, `goodall_claude_session_ids` | work blocks | From the work block record |
| `goodall_notes` | `goodall` transcripts | How many notes the transcript holds |
| `goodall_actor_label_rules_version`, `goodall_human_action_rules_version`, `goodall_export_rules_version` | all | The rules that made the values |
| `goodall_redaction_policy_version` | all, in a redacted database only | The redaction policy applied (`"0"`); the key is absent from an unredacted database |

## Not exported yet

Telemetry, ActivityWatch exports and subagent entries' actor labels.

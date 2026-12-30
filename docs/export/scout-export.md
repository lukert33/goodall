# The Scout export, version 10

`goodall export scout` builds an Inspect Scout transcript database of one
eval. It is derived data (ADR 0003): every run deletes the last database
goodall built and builds a new one from the raw records and the record repo.
The mapping below is `EXPORT_RULES_VERSION` in
`src/goodall/export/scout_additions.py`; change both together and raise the version.
Version 2 renamed the metadata keys that name other records to end in `_id`
or `_ids` (`goodall_work_block` became `goodall_work_block_id`), matching the
record files, and so did the fields of the records copied into `data`.
Version 10 leaves a work block's machine facts out of its event: the
Mac's hostname and its macOS, goodall and Claude Code versions (see
"Not exported yet" below). Version 9 leaves a transcript line goodall cannot read out of what Scout's
importer reads, so that one such line no longer stops the export (see "A
line goodall cannot read" below). An export that version 7 finished is
the same under version 9.
Version 8 says on each work block's transcript, and on each Claude
session inside a work block, which account mode its work blocks were
recorded in, `dedicated` or `mixed` (ADR 0021; `goodall_account_mode`
below).
Version 7 puts a note in place of the words of a session that were given
to an agent at the person's request (ADR 0048), in the transcript and in
the prompt's human-action event, and counts the blocks it replaced in
`goodall_given_words_noted` (see "Words given to an agent" below).
Version 6 carries the factual analysis layers that have been built (see
"Analysis layers" below): a stamp in `goodall-export.json`, and on each
Claude Code transcript a count of each layer's rows that point into it.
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

`sample-export.md` describes a sample of this export, redacted and not,
and of the metadata export, built from a made-up eval.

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

Beside it, `EVIDENCE.md` holds the evidence header (`evidence-header.md`),
which the summary also prints first: what the person says happened, from
an incident file given with `--incident <file>`, and when, who acted and
the moment marked, from the eval's timeline, which is built first when it
is not current. The person's words in it pass redaction even in an
unredacted export.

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
  event's kind, are kept even when a term occurs inside them, and so are
  the timestamps of its events, so the redacted transcripts are ones Scout
  can read (`redaction-rules.md`).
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

## A line goodall cannot read

A line of a copied transcript that is not JSON, is nested too deep for
Python to read, or is JSON but not an object holds no entry. goodall's
own readers (human actions, actor labels, the timeline) skip it and go on.
Scout's importer, as of inspect_scout 0.6.2, skips the first kind but
stops the whole import on the other two, and on a number too long for
Python to read, which goodall counts as not JSON (goodall-atkb, an
upstream issue the owner raises). So the export leaves every such line out
of what Scout's importer reads, in the same folder made for a session kept
under two project folders, above. The raw copy still holds the line, and
`source_uri` still names it.

What this cannot know: the line's content. A line cut short, perhaps when
the agent app stopped while writing it, loses whatever entry it was part
of, in goodall's counts and in Scout's transcript alike. A line Scout would
skip anyway is left out too, which changes nothing Scout makes. Once Scout
skips all of these lines itself, leaving them out changes nothing at all.

## Words given to an agent

The insights command (ADR 0048) may give an agent the words of a person's
sessions after they approve, and keeps a record of which sessions and
when (`sessions-given.md`). When such a session reaches this export, most
often because a continued session's transcript begins with a copy of its
parent's lines, the export puts this note in place of each prompt and
reply that was given:

> [Left out: these words were given to an agent on December 14, 2026 at the person's request.]

The words are the owner's; the date is the first time the words were
given after they were written, in UTC like every time in an export.

- **Which words.** Exactly the ones the insights command gives, chosen by
  the same code (`docs/attribution/session-words-rules.md`): the person's
  typed, queued and wrapped prompts, a slash command's arguments, and the
  agent's replies. Reasoning, tool calls and what tools gave back were
  never given and stay.
- **Which lines.** A line of a Claude Code transcript whose own
  `sessionId` names a session in the record, written at or before the
  last time that session was given. Lines written after it were never
  given and are exported as usual. A continued session's copy of its
  parent's lines keeps the parent's `sessionId`, so it is caught though
  the child was never given. A transcript in which no line names the
  session its file name says (a renamed file) is matched by its file name
  too. A subagent's lines (`isSidechain`, and files under
  `<session>/subagents/`) were never given and are never changed. A line
  Claude Code wrote with no time was never given either, because the
  insights command reads none. Claude Code also keeps a prompt's words
  in `queue-operation` lines (a prompt as it is queued) and a
  `last-prompt` line (the session's last prompt). These get no note and
  need none: Scout's importer reads only user, assistant and system
  lines, and the export folder holds only the database, so neither
  reaches an export. A test fails if either of those stops being true.
- **Where.** A reply's text block, a queued prompt's prompt, a slash
  command's arguments (its name stays), and each text block of any other
  prompt that holds words once what the harness wrote is taken out. Such
  a block is replaced whole, so a reminder in the same text goes with it.
  The prompt's human-action info event gets the same note in its
  `data.text`, or `data.arguments` for a slash command.
- **A slash command's expansion.** Claude Code writes the prompt a slash
  command expands into as a user line of its own, marked `isMeta`, whose
  parent (`parentUuid`) is the command's line, and repeats the arguments
  in it (`ARGUMENTS: ...`). Scout's importer passes over the command's
  line but imports the expansion, so each verbatim copy of the noted
  arguments in it gets the note too, on that line and on any `isMeta`
  line chained after it. The rest of the expansion is the command's own
  text, never given, and stays; an argument as short as a single word is
  replaced wherever it appears there. Each copy counts in
  `goodall_given_words_noted`.
- **Nothing it reads is changed.** As for a session kept under two project
  folders, Scout's importer reads a folder made for it in the account's
  temporary folder, where a transcript with noted lines is a new copy,
  and the raw copies stay as they were.
- **Both databases.** The note goes in before redaction, so the plain and
  the redacted database carry it, and redaction keeps it whole
  (`redaction-rules.md`).
- **A record that cannot be read stops the export.** A line of a newer
  shape than this goodall reads, a line that cannot be read, or a file
  that cannot be opened: the export, plain or redacted, writes nothing,
  because going on could put given words into it. The message names the
  file and line, and says to update goodall for a newer line, and
  otherwise to report it. A copied transcript that cannot be read stops
  the export the same way; the message names the file and says to make
  sure this macOS user account can read it.
- Only Claude Code transcripts reach this export, so only the record's
  `claude` sessions apply. A Codex or Antigravity import added later has to
  honor the record too.

The timeline is unchanged: only the export reads the record.

## Events goodall adds

Every added event has `goodall_actor_label` and other `goodall_` keys in its
metadata, and an id that stays the same from one export to the next.

| What | Inspect event | Notes |
|---|---|---|
| Tool call approved (`tool_call_approval_once`, `tool_call_approval_always`, `plan_approval`) | `ApprovalEvent`, decision `approve`, approver `human` | `call` is copied from Scout's tool event with the same id and placed just before it, in its span. When Scout kept no tool event, `call` has the tool's name and no arguments, and `goodall_tool_call_found` is false. |
| Tool call refused (`tool_call_rejection`, `permission_prompt_dismissal`) | `ApprovalEvent`, decision `reject` | `explanation` is what the person typed with the refusal, if anything. |
| Answer to the agent's question tool (`question_answer`) | `InputEvent`, outcome `accepted` | `input` and `input_ansi` are the answers, one per line. |
| Interruption | `InterruptEvent`, source `user_cancel` | Inspect has no value for a person pressing Escape; `user_cancel` is the nearest. |
| Every other human action, including `blocked_prompt` (refused by the prompt gate) | `InfoEvent`, source `goodall.human_action` | `data` holds the action's fields, as in human-action-rules.md; a prompt whose words were given to an agent has the note in place of them (see "Words given to an agent"). |
| Work block | `InfoEvent`, source `goodall.work_block` | At its start; `data.effective_workstream` applies any work block fix. `data` holds the record's fields but not its `machine` facts. Label `harness`. |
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
| `goodall_account_mode`, `goodall_account_modes` | all | The same, for the account mode each work block was recorded in (ADR 0021): `dedicated` or `mixed`. A work block recorded before goodall wrote the account mode is `dedicated`, since every eval account was dedicated then; one whose record holds any other value (only a hand-edited file can) adds nothing to the list. New in export rules version 8 |
| `goodall_human_entries`, `goodall_ai_entries`, `goodall_harness_entries`, `goodall_unlabeled_entries` | Claude sessions | Entries of the session's own transcripts by actor label (actor-label-rules.md), each entry once |
| `goodall_human_actions`, `goodall_human_actions_by_kind`, `goodall_refused_prompts`, `goodall_unfamiliar_entries` | Claude sessions | Human actions from the session and its subagents, each entry once |
| `goodall_given_words_noted` | Claude sessions | How many blocks of words in the raw copy the transcript was made from have the note in their place, because they were given to an agent; 0 when none. Each part of a session split by /clear carries the whole file's count |
| `goodall_started_at`, `goodall_ended_at`, `goodall_end_state`, `goodall_claude_session_ids` | work blocks | From the work block record |
| `goodall_notes` | `goodall` transcripts | How many notes the transcript holds |
| `goodall_actor_label_rules_version`, `goodall_human_action_rules_version`, `goodall_export_rules_version` | all | The rules that made the values |
| `goodall_redaction_policy_version` | all, in a redacted database only | The redaction policy applied (`"0"`); the key is absent from an unredacted database |

## Analysis layers

The export carries every factual analysis layer built in the log directory
(`docs/analysis/analysis-layers.md`, ADR 0026), read by
`src/goodall/export/analysis_layer_reading.py`. It reads each layer's
database from `analyses/<layer>/<layer>.sqlite3` on disk, because the export
may not import the analysis code (ADR 0033). No event address, path or text
from a layer leaves the Mac: only its versions and counts.

**The stamp.** `goodall-export.json` holds `analysis_layers`, one item for
each layer carried, read from its `metadata` table (ADR 0017):

```json
"analysis_layers": [
  {
    "layer": "document_fidelity",
    "kind": "factual",
    "rules_version": "1",
    "built_at": "2026-11-16T12:00:00.000000Z",
    "versions": {
      "goodall_version": "0.1.0",
      "timeline_schema_version": "5",
      "timeline_rules_version": "9",
      "actor_label_rules_version": "2",
      "human_action_rules_version": "4",
      "activitywatch_rules_version": "1"
    }
  }
]
```

`versions` holds every other key of the layer's `metadata` table that ends
in `_version`, as it is: goodall's version, the timeline's versions, and
`<lower layer>_rules_version` for each layer it reads. No other key is
carried. This is a door out of the Mac, so nothing a layer wrote is trusted
to be free of private text: every value carried must look like a version, a
time or a name (letters, digits and `_.:+-`, up to 64), and the layer's
name, which becomes part of each count's key, must be a plain lower-case
name. A layer breaking either rule is left out as unreadable. A layer never built is absent, and the list is empty
when there are none. `goodall export scout --json` gives the same list as
`analysis_layers`.

**The counts.** Each Claude Code transcript gets `<layer>_<table>_count` for
each of the layer's tables that holds an event address (`kept_in`, `path`,
`position`, `content_block` and `kind`): how many of the table's rows point
into the raw copy the transcript was made from, that is, whose `kept_in` is
`log_directory` and whose `path` is that copy's path in the log directory.
A transcript none point into gets 0. For example
`columns.document_fidelity_delegated_edits_count > 0`.

What the counts cannot say:

- A row is counted by its own address only. A row pointing at a subagent's
  transcript is not counted on its session's transcript, because Scout's
  transcript is made from the session's own file.
- Each part of a session split by /clear carries the whole file's counts,
  as it carries the session's other metadata.
- When Scout makes one transcript of two copies of a session (see "A
  session kept under two project folders"), the transcript is counted by
  the copy its `source_uri` names; rows pointing at the other copy may be
  counted nowhere.
- A table whose name is not a plain lower-case name is not counted, with a
  warning that does not quote it. If two layers would give the same key
  (layer `a` with table `b_c`, and layer `a_b` with table `c`), the one
  later by name is left out as `name_clash`, with a warning.
- Tables with no event address, such as `document_fidelity`'s
  `sufficiency`, are not counted in this version, and `goodall` transcripts
  (work blocks, records outside them) get no counts.

**Left out.** A layer folder holding run folders, or a database whose
`kind` is `judgmental`, is a judgmental layer, and is left out. ADR 0043
lets a person ask for one by name or by a pattern such as `*`, with only
its fixed-list values and counts leaving until redaction covers text; that
path is not built yet (goodall-acp.17). A
database the export cannot read, or whose `layer` is not its folder's name,
is left out with a warning saying to build it again. The command says which
were left out and why; `--json` gives them as `analysis_layers_skipped`, a
list of `{"layer": ..., "reason": "judgmental" | "unreadable" | "name_clash"}`. A file
whose name starts with a dot is what an interrupted build left, and is
ignored.

## Not exported yet

Telemetry, ActivityWatch exports and subagent entries' actor labels.

Telemetry's account details are never exported. Claude Code puts the
person's email address (`user.email`), account id (`user.account_uuid`)
and organization id (`organization.id`) on every telemetry record. The raw
telemetry files keep them, as every raw record is kept, but whatever later
carries telemetry into the timeline, a layer or this export drops those
attributes at that point.
`test_telemetrys_account_details_appear_nowhere_in_the_export` in
`tests/export/test_export_scout.py` fails if any of them reaches the
database.

A work block's machine facts are never exported. Its record keeps the
Mac's hostname, macOS version, goodall's version and Claude Code's version
(`docs/capture/record-schemas.md`); the owner decided on 2026-11-17 that
the hostname does not leave the Mac before release, and the other three go
with it. The work block's event has no `machine` key in its `data`, in
either database. Claude Code's version can still appear in a transcript,
because Claude Code writes it on each line, which Scout's importer reads.
`test_a_work_blocks_machine_facts_appear_nowhere_in_the_export_redacted_or_not`
in `tests/export/test_export_scout.py` fails if any of them reaches either
database.

Agent briefings (`agent-briefings/` in the record repo,
`docs/capture/agent-briefings.md`) are not read, so nothing of one is in the
database: not its text, not the ids it names, and not `written_to`, the
path the file was written to. A briefing quotes marked mistakes word for
word, and ADR 0039 keeps a mistake's prose out of every export until a
redaction policy admits it, as ADR 0031 does for a note's. `written_to` may
hold the Mac account's name, and ADR 0016 counts file paths among the most
private text. Whether a release may later carry `written_to` reduced to a
file name is for the release's redaction policy (goodall-5rj.1).
`tests/export/test_export_scout.py` fails if any of it reaches the database.
Judgmental analysis layers, and any layer's values joined to the events
they are about (goodall-acp.10.8, "Decide how a release keeps an analysis
layer's values joined to their events").

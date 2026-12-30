# The timeline: rules version 21, schema version 11

The timeline is a derived record, one for each eval, that lists in time order
what happened: what the person did in each application, what they asked an
agent, which tools the agent used and how they ended, and the notes written
(`GLOSSARY.md`, ADR 0019, ADR 0029). This page says what it holds, the rules
that decide that, and how to read it.

It is one SQLite file in the log directory, `timeline/timeline.sqlite3`,
readable only by the macOS user account the eval runs in. Nothing is stored
only there. Goodall builds it whole from the raw records each time, so it can
be deleted at any moment and built again.

## The column rule: read this first

**An entry holds only times, numbers and values from fixed lists, plus a
pointer to its place in a raw record.** Anything a person or a website could
have written stays in the raw record: a prompt, a reply, a tool's input or
output, a window's title, a page's address, a file's path, a workstream's
name, a note.

The rule is code, in `src/goodall/attribution/timeline_entries.py`: the lists, and a check
that every entry passes before it is written. An entry with a value off its
list is left out and the build says so. Three things follow from it:

- **A name that is not on a list is not kept.** A tool goodall does not list is
  `other_tool`, and every tool reached through MCP is `mcp_tool`. An
  application goodall does not list is `other_application`. A model goodall
  does not list is `other_model` (from version 19): it hides which model it
  was, though anyone can name a model (a fine-tuned model's id can hold a
  client's name), and the raw record still names it. The pointer leads to
  the real name. To have a name kept, add it to `KNOWN_TOOLS`,
  `KNOWN_APPLICATIONS` or `KNOWN_MODELS` and raise `TIMELINE_RULES_VERSION`.
- **The pointer is the one exception.** It is the raw record's path, which is
  not from a list. For a Claude session it holds the project folder's name,
  which Claude Code makes from the folder the agent ran in, and a file-edit
  backup's (`memory_backups`) holds the name of the config folder the
  session used, made the same way, and a hash of the file's path. For ActivityWatch
  it holds the Mac's hostname. For a record in the record repo it holds the
  record's id, which holds the contributor's id. The one other text is the
  commit id of a mistake an agent briefing quoted (`quoted_mistakes`), which
  is checked to be a full git commit id.
- **The timeline is never shared as it is.** It is close to shareable, and a
  release (ADR 0017) still drops the pointers, replaces ids and coarsens times.

## Reading it

`goodall timeline` shows the work block running now, or else the last one
that ended: one line for each entry, at its time of day, with who did it,
what it was and where it came from. A work block still running is shown as
it stood when the command started (see "A work block still running" below).

| Option | What it does |
|---|---|
| `<work block id>` | Given first, by itself, as for `goodall fixblock`: shows that work block instead. The id is the one `goodall stop` and `goodall timeline` show; the running work block's id shows it as it stands. A work block nobody stopped, which has had no activity for longer than three hours and is not closed yet, is not shown: it says to run `goodall status`, which closes it, and exits 1, with or without its id. For a deleted work block (`goodall delete`) it says that what the work block captured was deleted, and exits 1. For an id the timeline does not hold whose record file is there but cannot be read, in the record repo or still waiting in the log directory, it names the file, says how to look at it and put it back, and exits 1. |
| `--pointers` | Adds where each entry is in a raw record: the folder, the path inside it, the line or the event, and the content block. |
| `--all` | Shows the bookkeeping lines of a transcript too (kind `entry`). |
| `--rebuild` | Builds the timeline again from the raw records first. A running work block's is always built afresh. |
| `--json` | Prints one JSON document with the keys `work_block`, `entries`, `entries_not_shown`, `rule_versions`, `warnings` and `failures`. `work_block` has `id`, `active`, `started_at`, `ended_at` and `end_state` (both null while it runs), `shown_until_at` (when it ended, or, while it runs, when the command started) and `raw_record`. |

### The history on this Mac, with no eval

`goodall timeline --since <YYYY-MM-DD> --until <YYYY-MM-DD>` (Beads
`goodall-02gh`) lists the Claude Code, Codex and Antigravity history on this
Mac instead of a work block, read in place, so a person with no eval can
point at one step of it. It chooses the sessions, threads and conversations
as `goodall report` does, and builds a preview timeline of them in a
temporary folder that it deletes (see "A preview timeline" below); nothing
is copied or kept. Each row also gives the day. `--repo <folder>` (more
than once for more) keeps only the Claude Code sessions and Codex threads
that worked in those repositories; every Antigravity conversation is listed
whatever it says. Sessions and threads goodall could not place in a
repository are listed too. `--all`, `--pointers` and `--json` work as above;
a work block id or `--rebuild` with these is a usage error (exit 2), and a
range with no history exits 1.

With `--json` the document's keys are `range` (`since` and `until` as
given), `entries`, `entries_not_shown`, `rule_versions`, `warnings` and
`failures`. Each entry's `address` has exactly the keys of an incident
file's `[[moment]]` (`docs/export/evidence-header.md`), pointing into the
applications' own folders (`claude_projects`, `codex_home`,
`gemini_folder`), which is what `goodall export metadata --since` reads. To
mark an entry, copy its `address` under `[[moment]]` and give the file to
that export with `--incident`.

What it prints is only what the timeline holds, so no private text is printed.
To read the text of an entry, open the file its pointer names: for a
transcript, the line with that number; for a copy of ActivityWatch's events,
the event at that place in the file's list, counting from 0; for a note, the
whole file.

Below the entries it says how to correct the record: a note is never edited,
and to correct the record you add a new note with `goodall annotate`
(ADR 0029).

Any program that reads SQLite can read the file too. For example, to count
the whole eval's entries by who did them and what they were:

```
sqlite3 timeline/timeline.sqlite3 "SELECT actor, kind, count(*) FROM entries GROUP BY actor, kind"
```

Or to count how often an agent read, wrote and edited its agent memory, one
row for each tool call (its result is marked too):

```
sqlite3 timeline/timeline.sqlite3 "SELECT memory_access, count(*) FROM entries WHERE kind = 'tool_call' AND memory_access IS NOT NULL GROUP BY memory_access"
```

In `goodall timeline`'s rows the same mark shows as `memory_read`,
`memory_write` or `memory_edit` after the tool, for example
`ai tool_call Read memory_read claude_code_terminal`; `--json` gives it as
each entry's `memory_access`.

### Reading what the memory held

The timeline never holds what a memory file said, but each access points to
where it is, on this Mac only, for `goodall logs --raw <path>` to print
(docs/capture/logs.md). Take the path from `goodall timeline --pointers`, or
from `--json`:

- **A read:** the `tool_result` entry's own pointer. Its line holds the file's
  text as the agent was given it.
- **A write or an edit:** the `tool_call` entry's own pointer. Its line holds
  the new text: the whole file for a Write, the text replaced and its
  replacement for an Edit.
- **The memory just before a write or an edit:** the `tool_call` entry's
  `memory_before`, Claude Code's backup of the file, copied into the log
  directory with the session (rule 7). `--pointers` adds it after the line
  as `memory before it: log_directory: claude-config/…/file-history/…`. It
  is empty when the agent created the file, which had no earlier text, and
  when the backup was not copied.

`goodall logs --raw` prints the line or the file whole, as it was recorded.
The backup is exact for the first change to a file after each prompt; for a
later change in the same turn it is the file as the turn began, because
Claude Code backs a file up once a turn. Whether memory text may leave the
Mac in an export is the owner's question on Beads issue `goodall-7cs.2`
("Decide where the text an agent's memory held at each access may be shown").

## What the timeline leaves out

A timeline holds only what goodall recorded, so work in an application
whose agent sessions goodall does not copy, or does not yet turn into
entries, would look like no work at all, and a Codex thread forked from a
thread goodall did not copy begins partway through. `goodall timeline`
names each such application it has evidence of, and counts such threads,
as a warning below the rows (`WARN`) and in the `warnings` of `--json`, for
the work block it shows, ended or running
(`src/goodall/attribution/timeline_gaps.py`). A warning changes nothing in
the timeline file; the third kind is worked out from entries in it.

The same warnings are shown, on standard error, when a work block ends and
a person reads the command that ended it: `goodall stop` and `goodall pause`
for the work block they end, and `goodall start`, `stop`, `pause` and
`status` for a work block goodall has just closed itself (forgotten, idle or timed out),
with `status --json` giving them in its `warnings`. They are worked out the
same way as `goodall timeline`'s, from the timeline just built, and never
change a command's exit code. None is shown when the timeline could not be
built, nor by `goodall check-time-limit` and `keep-recording`, whose output
nobody reads, nor by teardown or signing out.

A work block that `goodall check-time-limit` closed in the background has
its warnings held, with the paragraph saying it was closed, in
`work-blocks/held-closings/<work block id>.json` in the log directory
(`src/goodall/capture/held_closings.py`). The next `goodall start`, `stop`,
`pause` or `status` a person reads shows them once, before anything else,
and removes the file. A run by the menu bar icon, which drops what goodall
prints, a run with `--background`, and `status --json`, which a program
reads, leave them for later.

1. **An application in front with no agent session from it**
   (`application_in_front_without_agent_session`). ActivityWatch saw it in
   front during the work block, and no entry in the work block came from
   its agent sessions:

   | Application in front | Entries that count as from it |
   |---|---|
   | `Claude` | Claude entries from the Code tab (`claude_desktop_code_tab`) |
   | `ChatGPT` | Codex entries from the ChatGPT app (`codex_desktop`) |
   | `Codex` | Codex entries from `codex_desktop` or an originator goodall does not list (`other_source_application`) |

   The warning gives how long it was in front, cut to the work block, in
   whole minutes written out as words ("24 minutes", "1 hour and 5
   minutes"), or "under a minute": the project owner (2026-12-16) asks for
   units written out in sentences, and abbreviations such as "24 min" only
   in labels, like a timeline row. That time includes any time the
   person was away from the keyboard with the application still in front.
   For the Claude app, the words are the project owner's (2026-12-16): it
   says the active sessions were likely in the Anthropic cloud, not
   logging transcripts locally, and gives no next step. The ChatGPT and
   Codex warnings ask for a note with `goodall annotate`.
2. **Antigravity** (`agent_sessions_not_in_timeline`). Goodall copies its
   agent sessions when the work block ends but builds no entries from them
   yet (Beads `goodall-fs9.36`), so it is named whenever ActivityWatch saw it in front,
   or its hooks sent a heartbeat naming a conversation during the work
   block, with how long and how many conversations.
3. **A Codex thread forked from a thread not in the timeline**
   (`forked_thread_start_not_in_timeline`), from version 20. One or more
   entries `forked_from_thread_not_in_timeline` (Codex family rule 13) are
   in the work block: each such thread begins at its fork, with no first
   prompt. The warning counts them, says that Codex writes only what
   happens after a fork to the forked thread's file and that goodall
   copies a Codex thread only when it has a record inside a work block,
   and asks for a note with `goodall annotate` if the part before the fork
   matters.

What these cannot know:

- **What was done in the application.** Being in front is not working with
  an agent: the person may only have read a past conversation. The warning
  says only what was recorded, and, but for the Claude app's, asks for a
  note if work was done there.
- **Why the Claude app left no agent session.** Cloud sessions (Cowork,
  and Claude Code run in the cloud) are believed to keep no transcript on
  the Mac; that has not been verified, so the warning says "likely".
- **Work in an application that was never in front.** Without
  ActivityWatch, or for an application it never saw in front, rule 1 says
  nothing.
- **A captured application that also held uncaptured work.** One Code tab
  entry in the work block is enough for the Claude app to go unnamed, even
  if most of the time in front was in Cowork.
- **Other applications.** Only the applications in the table, and
  Antigravity, are named. A coding agent in an IDE such as Cursor, and a
  browser tab with a chat, are not.

## A work block still running

The eval's timeline holds only ended work blocks, because it is built from
the copies made when one ends. To show the work block still running,
`goodall timeline` builds a second timeline, for that moment only
(`src/goodall/attribution/timeline_active.py`), in a scratch folder,
`timeline/active-work-block/` in the log directory, and deletes it again:

1. Every agent session with a record between the work block's start and the
   moment asked is copied into the scratch folder, in the log directory's
   layout. One a person deleted is not. Nor is a session goodall started
   itself: the records in `goodall-started-sessions/` are copied instead,
   with capture's notes of records not borne out, so each is one
   `goodall_started_session` entry, as once the work block ends.
2. For an eval that includes ActivityWatch, its events since its last copy
   taken before the work block began are fetched into the scratch folder. In
   mixed account mode, where goodall keeps only what ActivityWatch recorded
   inside work blocks (ADR 0021, amended 2026-12-12), only the events from this work block's start to the moment asked are
   fetched.
3. A timeline is built there from those copies and the record repo, by the
   rules below, and the entries that overlap the work block up to the
   moment asked are shown. The moment is exact: an entry that began even a
   fraction of a second after it is left out, unlike an ended work block,
   which includes the whole of its last second.
4. The scratch folder is deleted. When it cannot be, a warning names it,
   because it holds copies of agent sessions; the next `goodall timeline`,
   or `goodall delete`, removes it.

What this cannot know, or changes:

- Nothing about the work block changes, and nor do the log directory's
  copies, the eval's timeline, or what goodall keeps about copies still to
  be made. Asking does not make a copy that `goodall stop` would not.
- An agent session's entries have the event addresses they will have once
  the work block ends, because a transcript only grows. An ActivityWatch
  entry's address names the copy it came from, which is thrown away, so it
  changes when the work block ends. An analysis layer keeps no address read
  from a running work block.
- A session goodall started is goodall's only when its transcript opens as
  goodall's own run does, as when the work block ends. One that does not is
  shown as the person's and its record makes no entry; capture notes it in
  the log directory only when the work block ends. While the work block
  runs, a `goodall_started_session` entry names no work block, even the
  running one its record names: the timeline points only at ended ones.
- What an agent or ActivityWatch has not yet written to disk is not shown.
- When ActivityWatch does not answer, or an agent session cannot be read,
  the rest is shown with a warning.
- With no ActivityWatch copy taken before the work block, the fetch holds
  all ActivityWatch has, as a first copy does, which can take a while.

## When it is built

- `goodall stop` builds it, after the agent sessions and ActivityWatch's data
  are copied and the work block's record is written.
- `goodall start` and `goodall status` build it when they have just closed a
  work block nobody stopped.
- `goodall timeline` builds it when there is none, when `--rebuild` is given,
  and when the file was built by another version of the schema or of any set
  of rules below. So a change of shape or of rules needs no migration.

`goodall delete <work block id> --delete-captured-data` deletes the timeline
whole, because it holds the deleted work block's row, its entries and
pointers naming its transcripts. Nothing is lost: `goodall timeline` or the
next `goodall stop` builds it again from the raw records left, without that
work block.

A build writes a new file and then puts it in place of the old one, so a
build that fails or is interrupted leaves the last good timeline. A problem
while building is a warning: the raw records are untouched, and `goodall
timeline --rebuild` builds it again. That holds for an error nobody
expected too, such as a raw record in a shape no rule has met: `goodall
stop` still succeeds, and the warning names the kind of error and never its
message, which could quote the record. `goodall timeline` reports the same
as a failure and exits 1.

Building reads every copied transcript. On a synthetic eval of 300 Claude
sessions and 420 MB of transcripts it took about 10 seconds and gave a 100 MB
file. Not measured on a real eval.

## What it holds

Times are text in UTC, always written `2026-11-16T09:35:00.123000Z`, so
sorting the text sorts the times.

Every table's `id` is numbered afresh on each build, so an `id` means
something only inside one file. Anything outside it points at an entry by
its event address instead. The names follow the conventions in `AGENTS.md`.

### Event addresses

An entry's **event address** is `(kept_in, path, position, content_block,
kind)`: the raw record's folder and path, the place in it, the content block
within a transcript line, and the kind of entry (ADR 0026). An analysis layer
points at an entry by its address, never by its `id`. Every part but `kind` is
read from the raw record as it was written, so rebuilding gives every entry
the same address, and so does a new rules version that finds one more entry
on a line. A human action read from one tool result takes that block's place
as its `content_block`, so two refusals on one line have two addresses
(`docs/attribution/human-action-rules.md` lists the rules that do this). A unique index over `raw_record_id`, `position`, `content_block`
and `kind` (an empty part counts as -1) holds every entry to an address of its
own. A build that would give two entries one address is a fault in a rule: it
fails, names the address, and leaves the last good timeline in place.
`goodall timeline --json` gives the address as each entry's `raw_record`
(`kept_in`, `path`, `position`, `content_block`) and `kind`, and again as
one object, `address`, with all five keys: it pastes into
`goodall mistake change --origin` as it is.

**`metadata`**: `id`, `key` and `value`, one row for each fact about the file.

| key | value |
|---|---|
| `schema_version` | The version of the tables on this page |
| `timeline_rules_version` | The version of the rules on this page |
| `actor_label_rules_version` | `docs/attribution/actor-label-rules.md` |
| `codex_actor_label_rules_version` | `docs/attribution/actor-label-rules.md`, "The Codex family" |
| `human_action_rules_version` | `docs/attribution/human-action-rules.md` |
| `activitywatch_rules_version` | `docs/attribution/activitywatch-rules.md` |
| `goodall_version` | The goodall that built it |
| `built_at` | When |
| `records_without_a_time` | How many raw records are in no entry (see the rules) |

**`raw_records`**: one row for each raw record an entry points into.

| column | holds |
|---|---|
| `id` | A number |
| `kept_in` | `log_directory`, `record_repo`, or, read in place by a preview timeline, `claude_projects` for Claude Code's projects folder, (from version 12) `codex_home` for Codex's own folder, and (from version 17) `gemini_folder` for Antigravity's, `~/.gemini` |
| `path` | The path inside that folder, with forward slashes. The one text not from a list |

**`work_blocks`**: one row for each ended work block.

| column | holds |
|---|---|
| `id` | A number |
| `started_at`, `ended_at` | Times |
| `end_state` | `clean`, `abnormal` or `inferred` |
| `account_mode` | New in schema version 10. `dedicated` or `mixed` (ADR 0021): whether the work block was recorded in an eval account used for nothing else or in a person's own account. A record written before goodall recorded it is `dedicated`, since every eval account was dedicated then; a record holding any other value, which only a hand-edited file can, leaves it empty |
| `raw_record_id` | The pointer to its record. The record's file name is the work block's id |

**`entries`**: one row for each entry, numbered in time order.

| column | holds |
|---|---|
| `id` | A number |
| `started_at` | A time |
| `ended_at` | `started_at` plus the duration; the same time for a moment |
| `duration_seconds` | A number, or empty for something that happened at a moment |
| `source` | `claude`, `codex`, `activitywatch`, `record_repo`, (from version 13) `goodall` for goodall's own record of something it did itself, or (from version 17, in a preview timeline only) `antigravity` |
| `source_application` | `claude_desktop_code_tab`, `claude_code_terminal`, `claude_code_sdk`, `codex_exec`, `codex_tui`, `codex_desktop`, (from version 17) `antigravity_app`, `antigravity_cli`, `antigravity_ide`, or `other_source_application`; empty when the record does not say |
| `actor` | `human`, `ai` or `harness`; empty when no rule could say |
| `kind` | A human action's kind (`docs/attribution/human-action-categories.md`), or `tool_call`, `tool_result`, `message_text`, `thinking`, `entry`, `unfamiliar_entry`, `note`, `goodall_started_session` (from version 13), `agent_briefing` (from version 14), `forked_from_thread_not_in_timeline` (from version 20, Codex family rule 13) (a Codex prompt is `typed_prompt`, or `sdk_prompt` when the sender is undecided) |
| `line_type` | For a Claude transcript line, its type as Claude Code writes it (`user`, `assistant`, `system` and so on); for an Antigravity step (from version 17), its `type` when it is `USER_INPUT`, `PLANNER_RESPONSE`, `GENERIC`, `SYSTEM_MESSAGE` or `ERROR_MESSAGE` |
| `label_rule` | For a transcript line, the name of the rule that gave its actor label (`docs/attribution/actor-label-rules.md`) |
| `tool` | A tool goodall lists (the Codex tools listed are `exec`, `spawn_agent` and `wait_agent`), `mcp_tool` or `other_tool` |
| `application` | An application goodall lists, or `other_application` |
| `category` | A human action's provisional category (`docs/attribution/human-action-categories.md`) |
| `outcome` | `ok` or `error` for a tool result |
| `memory_access` | New in schema version 5. `read`, `write` or `edit` for a `tool_call` that read or changed the agent's memory, and for its `tool_result` (Claude family rule 7); empty for everything else. Never which file |
| `purpose` | New in schema version 6. For a `goodall_started_session`, what goodall started it for: `work_block_summary`, or `other_purpose` for a purpose goodall does not list; empty for everything else |
| `model` | New in schema version 8. For an entry a model wrote (its words, reasoning or tool calls; Claude family rule 8, Codex family rule 12), the model's id as the agent app wrote it when goodall lists it (`claude-fable-5`, `claude-fable-5-1`, `claude-fable-5-2`, `claude-haiku-5-5`, `claude-opus-4-8`, `claude-opus-5`, `claude-opus-5-5`, `claude-sonnet-5`, `claude-sonnet-5-5`, `gpt-6-luna`), or `other_model`. Empty for everything else: a person's prompt, a tool's result, anything the agent app wrote itself, an Antigravity step, and an entry whose record names no model. `goodall timeline --json` gives it as each entry's `model` |
| `work_block_id` | New in schema version 6. For a `goodall_started_session`, the `work_blocks` row of the work block it is about, when that work block is in the timeline; empty for everything else. `goodall timeline --json` gives it as the work block's id |
| `in_subagent` | 1 for a line of a Claude subagent's transcript, or of a Codex rollout whose own `session_meta` says an agent started it (Codex rule 8); otherwise 0 |
| `raw_record_id`, `position` | The pointer: the raw record, and the place in it. A transcript line's number, counting from 1 as `goodall.attribution.transcript_lines` counts them; an event's place in its file's list, counting from 0; empty for a record that is one file |
| `content_block` | For an entry made from one content block of a transcript line (a `tool_call`, `tool_result`, `message_text` or `thinking`, or a human action a rule read from one tool result, such as a `tool_call_rejection`), the block's place in the line's `message.content` list, counting from 0 as Claude Code numbered it. Empty for anything else: a human action read from the line as a whole (a prompt, a marker, a permission decision), a whole line, a line whose content is text, an ActivityWatch event, a record in the record repo |

**`briefed_work_blocks`**: new in schema version 7. For an `agent_briefing`
entry, one row for each work block whose marked mistakes it quoted, in the
order its record names them.

| column | holds |
|---|---|
| `id` | A number |
| `entry_id` | The `entries` row of the briefing |
| `raw_record_id` | The pointer to the work block's record in the record repo (`work-blocks/<id>.json`). The file name is the work block's id. The work block need not be in the timeline, and its record need not be there yet |

**`quoted_mistakes`**: new in schema version 7. For an `agent_briefing`
entry, one row for each marked mistake it quoted, in the order it quoted them.

| column | holds |
|---|---|
| `id` | A number |
| `entry_id` | The `entries` row of the briefing |
| `raw_record_id` | The pointer to the mistake's record in the record repo (`mistakes/<id>.md`). The file name is the mistake's id |
| `version` | The full git commit id of the version of the mistake quoted. Its words at that commit are what the briefing gave |

`goodall timeline --json` gives these as each entry's
`briefed_work_block_ids` (a list of work block ids) and `quoted_mistakes`
(a list of `mistake_id` and `version`), both empty for every other entry.

**`memory_backups`**: new in schema version 11. For a `tool_call` that wrote or
edited the agent's memory (Claude family rule 7), one row pointing at Claude
Code's backup of the memory file as it was just before, when that backup was
copied.

| column | holds |
|---|---|
| `id` | A number |
| `entry_id` | The `entries` row of the tool call |
| `raw_record_id` | The pointer to the backup in the log directory, `claude-config/<config folder, dashed>/file-history/<session id>/<file key>@v<version>`. The file key is the first 16 hex digits of the SHA-256 of the file's path, as Claude Code names it, never the path |

`goodall timeline --json` gives it as each entry's `memory_before`, an object
with `kept_in` and `path`, or null.

Which work block an entry belongs to is not stored. An entry with a duration
can lie across two work blocks, so belonging is a question of overlap:
`goodall timeline` shows every entry any part of which is inside the work
block, and the whole of the work block's last second counts. An entry's
`work_block_id` says something else: which work block a session goodall
started is about. A summary is written after its work block ends, so
`goodall timeline` shows that entry under the work block it ran in, if any,
not under the one it is about.

## Rules

Each rule is a function in the module named. Change a rule, its function and
this page in the same commit, and raise `TIMELINE_RULES_VERSION` (ADR 0004).

### Claude family transcripts (`src/goodall/attribution/timeline_claude.py`)

Read from `transcripts/` in the log directory: each Claude session's
transcript and its subagents' transcripts. Earlier copies kept in
`superseded-transcripts/` are not read. A preview timeline (below) reads
Claude Code's projects folder in place instead, which has the same layout,
by the same rules.

1. A line with no time is in no entry. The time is the line's top-level
   `timestamp`. Titles, modes and other bookkeeping lines carry none; they are
   counted in `records_without_a_time`, as is a line that is not JSON or is
   nested too deep for Python's JSON reader.
2. Each human action the human-action rules find on the line is an entry
   whose actor is `human` and whose kind is the action's kind. A prompt sent
   through the SDK (`sdk_prompt`) has no actor: whether that is the person is
   undecided.
3. Unless the line's actor label is `human`, the line also gives entries
   labeled with its actor: one for each tool the model asked for
   (`tool_call`), each tool result (`tool_result`, `ok` or `error`), each piece
   of the model's words (`message_text`) and of its reasoning (`thinking`). A
   line with none of these is one `entry`.
4. A line the person produced gives no entry of its own; its action entries
   stand for it. So a tool result that carries the person's approval or
   refusal appears as that approval or refusal, and not as a tool result too.
5. An entry made from one content block holds the block's place in the line's
   `message.content` list in `content_block`. The place counts every item in
   the raw list, including any goodall does not read, so it is the place
   Claude Code gave it. A human action read from one tool result holds that
   block's place too; one read from the line as a whole has none.
6. New in version 7. A line whose entry (its `sessionId` and `uuid`) is also
   in another transcript read with it gives no entry there: it is in the
   timeline once, from the transcript first by path, compared folder by
   folder. Claude Code sometimes keeps one session's transcript under two
   project folders, and both are copied verbatim. A forked session's copies
   of its parent's entries are not affected: they are counted in the
   parent's transcript, as before (human-action rule 0b in
   [human-action-rules.md](human-action-rules.md)).
7. New in version 9. A tool call that reads or changes one of the agent's
   memory files (agent memory, `GLOSSARY.md`) is marked in `memory_access`,
   and so is its `tool_result`, found by the tool call's id: `read` for
   `Read`, `write` for `Write`, and `edit` for `Edit`, `MultiEdit` and
   `NotebookEdit`. The file is the tool input's `file_path`, or
   `notebook_path`. It is a memory file when its path has the folders
   `projects/<one folder>/memory/` followed by a file, at any depth, or ends
   `projects/<one folder>/MEMORY.md`. The folders above `projects/` are not
   checked, because the timeline does not know which config folder the
   session used (`~/.claude`, `$CLAUDE_CONFIG_DIR`, or another account's
   home), so a folder of the person's own laid out the same way is counted
   too. The path is read to decide and is never kept, as the column rule
   requires. The mark is a column and not a kind of its own, because the
   kind is part of the event address: every entry keeps the address it had
   in version 8. What the memory held at each access is not in the
   timeline: the pointer leads to it (the `Read`'s result, the `Write`'s
   input, or Claude Code's backup of the file edited).
   New in version 21: a `tool_call` marked `write` or `edit`, read from the
   log directory, also points in `memory_backups` at Claude Code's backup of
   the memory file as it was just before. That backup is the latest one of
   the file taken at or before the tool call, by the snapshot lines of the
   Claude session's own transcript (a subagent's change is read against its
   session's), or version 1, which Claude Code takes just before the first
   change of a file in a session and no snapshot names. The rules for
   naming and choosing a backup are shared with the document-fidelity
   layer (`src/goodall/attribution/claude_file_history.py`). There is none
   when the agent created the file, when the backup was not copied, and in
   a preview timeline, which reads Claude Code's folders in place. Every
   entry keeps the event address it had in version 20. The shape was
   checked against the names of the memory folders in the development
   account on 2026-12-09 (names only): both `projects/<folder>/memory/` and,
   in one older project, `projects/<folder>/MEMORY.md` were there.
8. New in version 19. Every entry rule 3 makes from an assistant line (its
   `message_text`, `thinking` and `tool_call` entries, or its one `entry`
   when it has none of these) holds the line's `message.model` in `model`,
   when goodall lists it, and `other_model` otherwise. A model of
   `<synthetic>`, an empty one, or none leaves `model` empty: Claude Code
   wrote that line without calling a model (actor-label rule
   `harness_wrote_assistant_entry`). Every other entry has no model: a
   person's prompt and any other human action, a tool's result, and every
   other line. A human action is never by a model, so counting entries by
   model counts a person's under empty.

   What rule 7 cannot see:

   - A shell command on a memory file (`cat`, `echo >>`, `sed` through
     `Bash`), and a search over the memory folder (`Grep`, `Glob`): only a
     tool that names one file in its input is read.
   - A memory folder Claude Code has been set to keep somewhere else, whose
     path no longer has this shape.
   - The memory index Claude Code loads by itself at the start of a
     conversation, which leaves no tool call. Copying it when a Claude
     session starts is Beads issue `goodall-fs9.48` ("Copy the memory index
     when a Claude session starts").
   - When a tool call was made. A Claude session that goes on into a work
     block is copied whole (ADR 0034), so accesses from before the work
     block are marked too; `goodall timeline` shows only the entries inside
     the work block it shows.

### Codex family rollout files (`src/goodall/attribution/timeline_codex.py`)

Read from `codex/` in the log directory: `sessions/<yyyy>/<mm>/<dd>/` and
`archived_sessions/`. Earlier copies in `superseded-codex/` are not read.
A preview timeline (below) reads Codex's own folder in place instead, by
the same rules.
Who each entry is by is decided by the rules in `actor-label-rules.md`,
"The Codex family".

1. A line with no time (its top-level `timestamp`), or that is not JSON or is
   nested too deep to read, is in no entry and is counted in `records_without_a_time`.
2. Only `response_item` records, and from version 10 `compacted` records
   (rule 10), give entries. Each turn is in the file twice, as
   `response_item` and as `event_msg` (`item_completed`); reading both
   would count it twice. Every other record type is bookkeeping and is in
   no entry (and not counted), `inter_agent_communication_metadata`
   included: it says only whether the `agent_message` after it starts a
   turn. From version 19 a `turn_context` is read for its model (rule 12).
   From version 20 a fork's own `session_meta` can give one entry (rule 13).
3. A user message is one entry: `typed_prompt` by `human`, `sdk_prompt` with no
   actor, or `entry` by `harness` for injected context. An assistant message
   is one `message_text` for each `output_text` item. `reasoning` is one
   `thinking`; `custom_tool_call` one `tool_call`; `custom_tool_call_output`
   one `tool_result` (given its call's tool by `call_id`); from version 11,
   `function_call` and `function_call_output` the same, as a tool called
   through the general function interface (`spawn_agent`, `wait_agent`); a developer
   message or `additional_tools` one `entry`; from version 10,
   `agent_message` (a message another agent of the same run sent this
   thread) one `entry` by `ai`; any other type one `unfamiliar_entry` with
   no actor.
4. An entry made from one item of a message's `content` list holds the
   item's place, counting from 0, in `content_block`. The position is the
   line's number, counting from 1.
5. A tool result has no `outcome`: its record does not say whether the
   command failed (the `event_msg` copy does, but is not read).
6. A file in both `sessions/` and `archived_sessions/` (a thread copied before
   and after it was archived) is read only from `archived_sessions/`.
7. Changed in version 16. A compressed file (`.jsonl.zst`) is read, with
   Python's own `compression.zstd`, as the same file uncompressed would be:
   its lines get the same numbers, so an event address into it is the
   compressed file's path and the line's number. Python before 3.14 has no
   `compression.zstd`, so there each compressed file is passed over, as
   every one was before version 16, and each build says how many. A
   compressed file that cannot be decompressed, because it is cut short or
   damaged, gives no entries, not even from the lines before the damage, and
   a problem says so without naming the file. Damage zstd does not notice
   (a changed byte inside the data, with no checksum to catch it) can give
   wrong or missing entries and no problem. A rollout kept both plain and
   compressed (Codex compressed it after goodall copied it plain) is read
   once, from the plain file, on every Python: its event addresses stay the
   same after Codex compresses it, and a damaged compressed file does not
   hide a good plain one. What this cannot know: lines Codex wrote after
   goodall's last plain copy are only in the compressed file, and are left
   out. Rule 6 then picks `archived_sessions/` over `sessions/`.
8. New in version 8. A rollout's origin, its application and whether an
   agent started it, comes from its own `session_meta`: the first one in
   the file. Later `session_meta` records are passed over. A subagent's
   rollout holds its own `session_meta` first and then its parent's, so
   reading the last one, as version 7 did, gave the subagent's lines its
   parent's origin, and could label the prompts another agent sent it as
   the person's.
9. New in version 8. Every entry of a rollout whose own `session_meta` says
   an agent started it is `in_subagent`: its `thread_source` is `subagent`,
   or its `source` names a subagent (an object with a `subagent` key, such
   as `{"subagent": {"thread_spawn": ...}}`, or a string beginning
   `subagent`). Codex keeps no subagents folder, so this is the only place
   it says so.
10. New in version 10. A `compacted` record is one `entry` by `ai`: the
    moment Codex replaced the thread's history with a model's summary.
    Nothing inside it is read. Its `replacement_history` and
    `retained_context` hold copies of messages already in the file, which
    would count them twice, and the summary itself is encrypted. Like
    every `entry`, it is shown by `goodall timeline` only with `--all`.
11. New in version 15. A subagent's rollout begins with a replay of its
    parent's history, stamped at the moment of the fork, and its own
    `session_meta` (rule 8) names where the subagent's own records begin:
    `subagent_history_start_ordinal`. Every `response_item` or `compacted`
    record whose top-level `ordinal` is below it is the parent's history,
    replayed. It gives the entries rules 3 and 10 say, so each raw line
    keeps an event address (ADR 0026), but each is by `harness` with the
    actor-label rule `codex_replayed_from_parent`, and a user message there
    is an `entry`, not a prompt. The person's prompts and the model's work
    are counted once, in the parent's rollout, as the Claude family's
    copies of a forked session are (actor-label rule 0). Before version 15
    they were counted again, so a block whose main thread had 10 turns
    showed 22 prompts (`goodall-wbw`).

    The start is compared with each record's `ordinal`, not its line: in
    every subagent rollout seen the two agree, but a rollout made by
    `codex exec fork` began at ordinal 35. A record with no `ordinal`, or a
    rollout whose own `session_meta` has no whole-number start, has nothing
    marked. Checked against a real subagent rollout on 2026-12-09
    (codex-cli 0.171.0-alpha.13.2): its start was 17, and the record with
    `ordinal` 17 was the first written after the fork, a moment later than
    every record before it.

    What rule 11 cannot know:

    - **Which records Codex wrote for the subagent at the fork.** Two
      developer messages just before the hand-over were in no other
      rollout: Codex wrote them for the subagent when it spawned it. They
      come before the start, so they are marked replayed too. Both are by
      `harness` either way.
    - **Which thread is the parent.** The `session_meta` names it
      (`forked_from_id`), but no column holds it; `in_subagent` says only
      that an agent started the thread.
    - **A fork that is not a subagent.** A thread forked with
      `codex exec fork` names its parent in `forked_from_id` and carries no
      start ordinal, so nothing in it is marked replayed. The one seen
      (2026-12-09) replayed nothing: its `session_meta` pointed back at the
      parent's file instead (`forked_from_ordinal_exclusive` and
      `history_base`), its ordinals went on from the parent's last, and
      every record after it was its own. Rule 13 says when the parent is
      not in the timeline. A fork that did replay its parent's history
      would have that history counted again.
12. New in version 19. A `turn_context` record names the model of the turn
    it starts, in `payload.model`. It stays in no entry, but every entry
    the model wrote after it in the same file holds that model in `model`
    (when goodall lists it, and `other_model` otherwise), until the next
    `turn_context`: an assistant message's `message_text` entries, or its
    one `entry` when it has no `output_text`; `thinking`; `tool_call`; and
    a compaction's `entry`. Before any `turn_context`, or after one that
    names no model, `model` is empty. Every other entry has none: a user or
    developer message, `additional_tools`, a `tool_result`, an
    `unfamiliar_entry`, and an `agent_message`, which another agent wrote to
    this thread, not this thread's model. In a subagent's rollout a
    `turn_context` before the hand-over (rule 11) is the parent's and is
    passed over, and every replayed entry has no model: the subagent's
    model comes only from its own `turn_context` records. Checked on
    2026-12-15: real `turn_context` records carry `payload.model`
    (`gpt-6-luna`).
13. New in version 20. A thread made with `codex fork` or
    `codex exec fork` gets a rollout file that holds only what happened
    after the fork. Its own `session_meta` (rule 8) points back at the
    thread it carries on from, in a `history_base` object (`thread_id`,
    `end_ordinal_exclusive`, `end_byte_offset`), and its records'
    `ordinal`s go on from there. When that thread is not among the threads
    the timeline reads, the `session_meta` line gives one entry,
    `forked_from_thread_not_in_timeline` by `harness`, at the line's time,
    with no actor-label rule, so a reader knows that the thread's first
    prompt and earlier turns are elsewhere. The thread is the one
    `history_base.thread_id` names, or `forked_from_id` when it names
    none; a `history_base` that names no thread gives the entry too. An
    eval's timeline reads every thread copied in any work block, so a fork
    whose parent was copied in this work block or an earlier one gives no
    entry; a preview timeline reads only the threads chosen. Only
    `history_base` counts: a subagent's `session_meta` names its parent in
    `forked_from_id` too, but its file replays that history (rule 11).
    Positions stay line numbers, so a fork's ordinals starting partway
    through change no event address. Seen 2026-12-17 with codex-cli
    0.177.1 (Beads memory `codex-fork-and-codex-home-2026-12-17`).

    What rule 13 cannot know:

    - **Which thread was forked from, from the entry.** No column holds a
      thread's id; the pointer leads to the `session_meta`, which names it.
    - **A fork made before the work block.** The entry is at the moment of
      the fork. A fork made earlier and used in this work block has its
      entry outside it, so `goodall timeline` does not show it, nor warn of
      it, for this work block.
    - **Whether the parent was ever copied.** A parent copied and later
      deleted (`goodall delete`) is not read, so the fork is marked.
    - **A running work block's parent from an earlier one.** While a work
      block runs, its timeline is built from this work block's copies
      only, so a fork whose parent was copied in an earlier work block is
      marked until the work block ends.

What these rules cannot know about a compaction and an agent message:

- **What started a compaction.** Claude Code's record says whether the
  person asked (`/compact`) or Claude Code did it on its own; Codex's
  `compacted` record does not. Its `resume_metadata.turn_attribution.turn_trigger`
  names what started the turn, not the compaction.
- **Which agent wrote an agent message.** Its `author` and `recipient` are
  agent paths (`/root`, `/root/<name>`). Goodall does not keep them, so an
  entry says that another agent wrote to this thread, not which one. Each
  message is in the receiving thread's rollout; what the sender did to
  send it is a `spawn_agent` `tool_call` in its own rollout (version 11).
- **A function call's namespace.** A `function_call` names a `namespace`
  (`collaboration` was seen), which goodall does not read. Only
  `collaboration` calls were seen. A tool from an MCP server sent this way
  with a bare name would be `other_tool`, not `mcp_tool`: how Codex names
  one has not been seen. Older Codex versions sent shell commands
  (`shell`, `exec_command`) as `function_call` too; those are `other_tool`
  calls by `ai`. A `wait_agent` result has no `outcome`, as no Codex tool
  result does.
- **A spawn replayed into the subagent.** A subagent's rollout repeats its
  parent's `spawn_agent` call. From version 15 the copy is a `tool_call` by
  `harness`, labeled `codex_replayed_from_parent` (rule 11), and the
  model's call is counted once, in the parent's rollout.

A reverted thread's second rollout file is read like any other. Whether it
repeats the first file's records has not been seen, so its entries may be
there twice, at different addresses.

### Antigravity conversations, in a preview timeline only (`src/goodall/attribution/timeline_preview_antigravity.py`)

From version 17, a preview timeline (below) reads Antigravity's
conversations in place, from `~/.gemini`. These rules are a coarse stand-in
(Beads `goodall-r6f9`): an eval's timeline does not read the copies a work
block makes in `gemini/` yet, and who wrote each step is not decided
(Beads `goodall-fs9.36`).

1. A conversation's steps are in its whole transcript,
   `<application folder>/brain/<id>/.system_generated/logs/transcript_full.jsonl`,
   and in its chunks, `.../logs/chunks/transcript_full/*.jsonl`, which hold
   the same steps in pieces. The whole transcript is read first, then each
   chunk in order of its name, and a step is read once, from the first
   file that holds its `step_index`. A step with no `step_index` is read
   wherever it is.
2. Each step with a time (its `created_at`) is one `entry`, at a moment,
   its position the line's number counting from 1. A line with no time, or
   that is not JSON, is in no entry, and is counted.
3. Its `actor` and `label_rule` are empty: no versioned rule decides who
   wrote an Antigravity step yet, so none is guessed from its `source`.
4. Its `line_type` is the step's `type` when it is one listed above, and
   empty otherwise.
5. Its `source_application` is the application folder's: `antigravity/`
   gives `antigravity_app`, `antigravity-cli/` `antigravity_cli`, and
   `antigravity-ide/` `antigravity_ide`. A step does not name the
   application that wrote it.

Nothing else is read from a step: no text, tool name or model is kept. An
application folder that is a symbolic link is not followed.

### ActivityWatch copies (`src/goodall/attribution/timeline_activitywatch.py`)

Read from `activitywatch/` in the log directory (`docs/attribution/activitywatch-rules.md`,
"Copies in the log directory").

1. Each event is read by the rule for its bucket's type, the same rules that
   read an export. The entry's kind is the action's kind and its actor is
   `human`.
2. Events with one `id`, in one bucket, from one ActivityWatch (one
   `device_id`), whose times overlap or touch, are one entry, from the earliest
   start seen to the latest end seen, because copies overlap. Its pointer leads
   to the earliest copy that holds the event (copies are ordered by the moment
   in their folder's name), so a later, longer copy never moves the entry's
   event address. From version 18, two sightings with time between them stay
   two entries. In mixed account mode each copy holds one work block's time
   (ADR 0021, amended 2026-12-12), so an event that ran from one work block
   into the next was cut to each, and joining the pieces would claim the time
   between them, which no raw record holds.
3. An event without an `id` is an entry of its own.
4. An event no rule can read is in no entry and is counted: one in a bucket
   of an unknown type, one with no time, and one whose duration cannot be
   added to its start (not a number, or thousands of years long).

### The record repo, and goodall's own records (`src/goodall/attribution/timeline_records.py`)

Notes are read from `notes/`, and from `journal/` and `interventions/`,
which hold journal entries and interventions written before notes replaced
them (ADR 0029). Goodall reads each of those as a note and never rewrites it
(ADR 0028).

1. A note is one `note`, by `human`, at the moment it is about
   (`occurred_at`), not when it was written. A journal entry is a note about
   the moment it was written, and an intervention a note about the moment it
   happened. Nothing else about it is in the entry: not its text, and not an
   intervention's category or decision, which stay in its file.
2. A work block is not an entry. Each ended one is a row of `work_blocks`,
   including one whose record is still waiting in the log directory. A work
   block still running is not in the eval's timeline (`goodall timeline`
   shows it from a timeline of its own; see "A work block still running"). Neither is a deleted work
   block (`goodall delete`): its record no longer says when it ran, so it is
   passed over, and that is not a problem to report.
3. New in version 13. An agent session goodall started itself (ADR 0038),
   such as a headless Claude Code asked to summarize a work block, is one
   entry, read from its record in `goodall-started-sessions/` in the log
   directory: kind `goodall_started_session`, source `goodall`, actor
   `harness`, at the moment the record says it started, with no duration.
   It holds what for (`purpose`) and the work block it is about
   (`work_block_id`), and points at the record. The session's copy, in
   `goodall-started-session-copies/`, is not read: what goodall gave the
   model may hold a note's prose (ADR 0031), and none of the session's own
   lines are entries. A record that capture noted as not matching its
   session's transcript (`transcript-sync/goodall-started-sessions-not-matching/`,
   `docs/capture/claude-code-hooks.md`) is no entry: that session was copied
   into `transcripts/` as the person's, and is in the timeline as theirs by
   the Claude family rules, and a record written by hand must not vouch for
   itself here. What it cannot know: how long the session ran, whether it
   succeeded, and whether a person went on working in it afterwards (that
   later work is in its copy, which is not read). A record written by hand
   for a session that never ran still makes an entry: capture has no
   transcript to check it against. The metadata export leaves this entry out
   (`docs/export/metadata-export.md`).
4. New in version 14. An agent briefing goodall wrote
   (`goodall briefing write`, `docs/capture/agent-briefings.md`) is one
   entry, read from its record in `agent-briefings/`: kind `agent_briefing`,
   source `record_repo`, actor `human`, at `written_at`, with no duration.
   Its actor is `human` for the reason a note's is: the command refuses to
   run inside Claude Code. It names the work blocks the briefing quoted from
   (`briefed_work_blocks`) and each mistake it quoted with the version quoted
   (`quoted_mistakes`), as pointers to their records, and points at the
   briefing's record. Never in the entry: the briefing's text, which quotes
   the mistakes' prose, and `written_to`, the path the file went to, which
   may hold the Mac account's name. A record naming a work block id or a
   mistake id that is not a record id, or a version that is not a full
   commit id, is a problem and no entry: the ids become pointers, and a
   record changed by hand could name any path. What it cannot know: whether
   the person gave the file to an agent, which agent, or whether the file
   was changed after goodall wrote it. The metadata export keeps the entry
   like a note's, with its time, kind and actor and none of its pointers,
   so no id of a work block, mistake or briefing
   (`docs/export/metadata-export.md`). The Scout export does not read the
   timeline, and reads no briefing record (Beads `goodall-d3gd`).

## A preview timeline

A preview timeline is built straight from Claude Code's projects folder
(`$CLAUDE_CONFIG_DIR/projects`, or `~/.claude/projects`), from version
12, Codex's own folder (`$CODEX_HOME`, or `~/.codex`), and from version 17,
Antigravity's (`~/.gemini`), each read in place with nothing copied, for
the backfill's preview report and the metadata export's preview. The
report calls `build_preview_timeline` in
`src/goodall/attribution/timeline_preview.py` with the Claude sessions'
transcripts, the Codex threads and the Antigravity conversations to read,
a range of time and a folder to write in.

- It holds what an eval's timeline holds, by the same rules and the same
  column rule, from Claude sessions and Codex threads, and coarse entries
  from Antigravity conversations by the rules above, which an eval's
  timeline does not hold: no ActivityWatch, no notes and no `work_blocks`
  rows.
- A Claude entry's pointer has `kept_in` `claude_projects`, and its path is
  the transcript's path inside the projects folder,
  `<project folder>/<session id>.jsonl`.
- A Codex entry's pointer has `kept_in` `codex_home`, and its path is the
  rollout file's path inside Codex's folder,
  `sessions/<yyyy>/<mm>/<dd>/rollout-<time>-<thread id>.jsonl` or
  `archived_sessions/<the same name>`.
- An Antigravity entry's pointer has `kept_in` `gemini_folder`, and its
  path is the transcript's path inside `~/.gemini`,
  `<application folder>/brain/<id>/.system_generated/logs/transcript_full.jsonl`
  or a chunk's.
- Only the sessions given are read, each with its subagents, and only the
  Codex threads given, by id. A compressed rollout file (`.jsonl.zst`) of a
  thread given is read only where Python has `compression.zstd` (Codex
  rule 7); elsewhere it is found and not read, and one problem says how
  many there were. Only the entries any part of which is inside the
  range are kept, the whole of the range's last second included.
- It is written to `preview/timeline.sqlite3` inside the folder the caller
  names, readable only by this account, so it never replaces an eval's
  timeline. A folder inside the projects folder, Codex's folder or
  `~/.gemini` is refused: nothing in a folder read is written or changed.
- What the Codex rules cannot know holds here too. In particular, a
  thread goodall itself started is read like the person's
  (`goodall-oqwk`). History replayed into a subagent's rollout is marked
  by Codex rule 11 here too, though only the threads chosen are read, so
  a subagent's parent may not be in the preview at all.

## Not in this version

- Reading an entry's text through `goodall timeline`. The pointer says where
  it is. `goodall logs` (`docs/capture/logs.md`) is the command for what
  was recorded and whether it is intact, and for printing a raw record
  (`goodall logs --raw`); `goodall timeline` is for what happened, in order.
- Telemetry. It is copied, and is in no entry.
- Any agent app but the Claude family and the Codex family (`docs/capture/source-applications.md`); Antigravity's agent sessions are copied but not read into an eval's timeline yet, and a preview timeline reads them only coarsely, one entry per step with no actor. `goodall timeline` says so when Antigravity was used in the work block it shows ("What the timeline leaves out").
- Codex human actions beyond a prompt (an interruption is a `turn_aborted` `event_msg`, and approvals are not seen in any record read).
- Which thread started a Codex subagent, or forked a thread (Codex rule 11).
- An entry's `model` in the metadata and history exports
  (`goodall export metadata`): the timeline holds it from version 19, and
  what an export carries off the Mac is a separate decision.
- Searching text, redaction, a release, and `goodall export scout` built from
  the timeline.

## Not confirmed

Built and checked against synthetic records only. Not yet run in a real eval
account: on transcripts a real Claude desktop app or Claude Code wrote, or on
a real copy of ActivityWatch's data, or on a Codex thread started from an application a person typed in (only `codex exec` threads were observed; the fixtures for a typed prompt are made by changing `originator`). The lists of tools and applications were
written from names seen in the development account on 2026-11-26 and from
memory, so a real work block will show which names are missing: they appear
as `other_tool` and `other_application`.

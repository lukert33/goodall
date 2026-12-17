# The metadata export

`goodall export metadata` writes a copy of a timeline that a person can
share: it holds no text from their sessions, theirs or their agents', but
in the tier that carries the redacted records of the steps they
highlighted ("The tiers"). It applies ADR 0017's release steps to the timeline
(docs/attribution/timeline.md). The code is
`src/goodall/export/metadata_export.py`.

Rules version: **15** (`METADATA_EXPORT_RULES_VERSION`). Change this file
and the version in the same edit as the rules.

## The tiers

New in rules version 11 (Beads `goodall-kmq9`, ADR 0047, at the owner's
request of 2026-12-14). An export of this family is one of these, lowest
first, by whose words it carries and when they were written:

| Tier | Asked for by | It holds |
| --- | --- | --- |
| Metadata, with what the person entered for the export | `--incident <file>`; on the setup page, "Metadata with export notes" | The metadata (the rules below), and first, in the evidence header (`evidence-header.md`), everything the person entered to make the export: what is claimed, the environment, what was harmed, and each highlight with its range, its context and its note. Redacted. No note (`goodall annotate`) and no marked mistake (`goodall mistake mark`) recorded at the time. |
| The same, with the annotations recorded at the time | `--notes-and-mistakes`; on the setup page, "Metadata with export notes and contemporaneous notes you added during work blocks", offered only when the days chosen hold one | The tier above, and after the evidence header the words of each note and each marked mistake recorded with goodall in the range, redacted and labeled as written at the time (below). |
| The same, with the records of the highlighted steps | `--highlighted-records`, with `--incident` and at least one highlight; named on the setup page "Redacted records of highlighted steps, metadata only for the rest of the selected range.", which does not offer it yet | The tier above, and for each step a highlight covers, from every application, its `record`: the part of its raw record that step is, redacted ("The records of the highlighted steps", below). Every other step is as the tiers below write it. |

Without `--incident` and without `--notes-and-mistakes` the export holds
no text anyone wrote, and its evidence header calls it "metadata only". The
header names the tier by what the export holds, never by what was asked
for: `--notes-and-mistakes` over a range with no note or mistake makes
the lowest tier's export, file for file, and the summary in Terminal says
so ("No annotation was recorded with goodall in these days, so this export
is the same as one made without asking for them."). The setup page does not
offer the tier over such a range.

Wherever a person reads about them (the setup page, the README, the
evidence header, Terminal), a note and a marked mistake are both
**annotations**, and a mistake is "marked", never the person's: they
recorded it, and the words do not say whose it was (the owner's review,
2026-12-14). The flag, the answers file's value and the key in
`timeline.json` keep the name `notes_and_mistakes`.

`--highlighted-records` implies `--notes-and-mistakes`: each tier holds
the one below it (ADR 0047's order), so an export of the highlighted
steps' records also carries the annotations recorded in the range, and
the summary in Terminal does not say that none were asked for. Without a
highlight it exports nothing and is a usage error (exit 2) that says to
give `--incident` a file with a `[[highlight]]`: the highlights choose
the records, and with none the export would quietly hold no record.

One more format is named on the setup page and not built: "A redacted
record".

### Annotations: notes and mistakes recorded at the time

- **Where they are read from.** The record repo: for an eval's export, this
  eval's; for a preview, the one this account's local settings name, if
  any. A person who never set goodall up to record has none.
- **Which are chosen.** For an eval's export, all of them. For a preview,
  those whose moment falls from the start of the `--since` day to the end
  of the `--until` day, in this Mac's time zone. A note's moment is the one
  it is about (`occurred_at`); a mistake's is when it was marked.
- **What leaves.** Its kind (`note` or `mistake`), that moment and when it
  was written, each cut to the minute in UTC, the fixed word `human` for
  who wrote it (goodall refuses both commands when an agent runs them), the
  export's own id of the work block running then, and its words after
  redaction policy version 0 (`redaction-rules.md`), with the record repo's
  term list.
- **What does not.** The record's id and its contributor; a mistake's
  origin, which is a pointer; and a mistake's postmortem summary, impact,
  who made it and where it was caught, which are added looking back and
  were not written at the time.
- **Whose words, as of when.** A note is never edited. A marked mistake may
  be changed later (ADR 0039), and the export carries its words as the
  person last saved them, never an earlier version from git: a person who
  took something out meant it gone. The README says both.
- **Where they go.** `README.md` gets a section "Annotations recorded at
  the time" after the evidence header, each one labeled "**Note**, written
  at the time by the person" or "**Mistake marked**, recorded at the time
  by the person", with its time as the header shows a time. A note the person
  backdated says the moment it is about and when it was written instead.
  `timeline.json` gets `notes_and_mistakes`, a list of `{"kind",
  "occurred_at", "written_at", "actor", "work_block", "text"}` in time
  order, left out when there are none. `--json` gives `counts.notes` and
  `counts.mistakes` (0 when none were asked for or found).
- **What cannot be read** is left out and counted in a warning, never
  named: a record's file name holds its contributor's id.
- **What it cannot promise.** Redaction replaces what its patterns find.
  A note may name a person, a file or a project, and the README says so
  beside the list of what is not in the export.

### The records of the highlighted steps

New in rules version 16 (Beads `goodall-5rj.6`, the format the owner named
on 2026-12-13 in `goodall-q55e`). With `--highlighted-records` the export
carries the words of the steps the person highlighted, redacted, and keeps
the rest of the range as metadata. The code that finds a step's record is
`src/goodall/attribution/step_records.py`, which only reads.

1. **Which steps.** Those `highlighted_entries` counts ("The context
   window"), in the sessions the highlights name: a highlight of one step
   carries that step's record; a range covers every entry, from every
   application, from its first step's time to its last's, and carries the
   records of those in the agent session of its first step or of its last
   (with that session's subagents). A range's stretch of time can hold the
   steps of another session working in parallel, perhaps in another
   project: those are counted, and stay metadata only, with `record` set
   to `null`, and the evidence header says how many (the coordinator's
   default on `goodall-5rj.6`, 2026-12-17). Each record is carried once.
2. **What a step's record is.** The part of its raw record that the entry
   stands for. For a Claude Code line, the content block the entry is (a
   reply's words, the agent's reasoning, a tool call with its input, a
   tool's result), or the line's whole `message.content` when the entry is
   the line (a typed prompt, an interruption), or a prompt the person
   queued while the agent was busy, from its `attachment`. No other
   attachment is carried: Claude Code also writes attachments for a
   CLAUDE.md it read, a file's contents and a task's output, which are
   not a step's words. For a Codex line, the item of the payload's `content` the
   entry is, or else the whole `payload`. For an Antigravity step, the
   step. Its words are carried as they were written, the harness's own
   (a reminder it put in a prompt) included, because they are the record.
3. **What is carried, and what is not.** The line around the part is
   never read into the export: the folder the session worked in, its
   branch, its session id, the line's own id and time, and Claude Code's
   second copy of a tool's output (`toolUseResult`). Inside the part, only
   the keys goodall names for its kind are carried (`CARRIED` in
   `step_records.py`), and every other key stays on the Mac, so a key a
   later version of an agent app adds is not exported until someone
   chooses to carry it:

   | Kind of part | Keys carried |
   | --- | --- |
   | Claude Code: a reply's words, reasoning | `type`, and `text` or `thinking` |
   | Claude Code: a tool call | `type`, `input` |
   | Claude Code: a tool's result | `type`, `content` (each block of it by this table, or a dictionary of the tool's own, with no `type`, as its JSON text), `is_error` |
   | Claude Code: a queued prompt | `type`, `prompt` (each block of it by this table) |
   | Codex: a message | `type`, `role`, `content` (each item: `type`, `text`) |
   | Codex: reasoning | `type`, `summary` and `content` (each item: `type`, `text`) |
   | Codex: a tool call | `type`, and `arguments`, or `input` and `status` |
   | Codex: a tool's output | `type`, `output` (a text, each item: `type`, `text`, or a dictionary of the tool's own, with no `type`, as its JSON text) |
   | Codex: a shell call | `type`, `action` (of it: `type`, `command`), `status` |
   | Antigravity: a step | `source`, `type`, `status`, `content`, `thinking`, `tool_calls` (each: `args`) |
   | Any other kind | `type` |

   So what is not carried includes the record's ids and pointers (`id`,
   `uuid`, `tool_use_id`, `call_id`, `source_uuid`, Codex's
   `internal_chat_message_metadata_passthrough` with its turn id and
   time), a `signature` or `encrypted_content`, which are not words, a
   tool's own name wherever the format puts it (`name`, a tool
   reference's `tool_name`, Codex's `namespace`, an Antigravity tool
   call's `name`: the entry already gives the tool from goodall's list,
   and an MCP server's name is in the raw one), and every time to the
   second (`created_at`, `timestamp`, `step_index`). A tool call's input
   and a tool's own output are carried whole, every key in them, since
   they are the agent's and the tool's words: a `name` inside a tool's
   input is whatever the agent meant by it. A tool's output that is a
   dictionary of its own, where the format has a text or a list of parts,
   is carried as its JSON text, so every word of it, an `id`'s value
   included, passes the redaction below as one text.
4. **Redacted.** Every text in the record, and every key of a dictionary
   in it (a tool's input can be keyed by a file's name), passes redaction
   policy version 0 (`redaction-rules.md`), with the record repo's term
   list: for an eval's export, this eval's; for a preview, the one this
   account's local settings name, when there is one. A term list that is
   there and cannot be read as text stops the export before anything is
   written (`term_list_unreadable`, the failure `goodall export scout
   --redact` gives), here and wherever the export carries words: with
   `--incident` or `--notes-and-mistakes` too. With no term list, the
   export runs, and Terminal says where one goes ("There is no term list
   at <file>, so no names were replaced."), or that no record repo is set
   up to hold one. For a preview, local settings that are not there mean
   no record repo; local settings that are there and cannot be read or
   checked stop an export that carries words, with the failure that says
   what to fix in them, since the record repo they name may hold a term
   list. `--json` gives `term_list`: the term list's path when the words
   passed one, or `null` when they passed none (no words leave, no record
   repo, or no file). One redactor serves
   the whole export, so a value is the same placeholder in the evidence
   header, the annotations and the records. Two keys of one dictionary
   that redact to the same text (`Zebra.txt` and `zebra.txt`, with "Zebra"
   in the term list) both keep their values: the second key gets a number
   after it, `[TERM_1].txt (2)`.
5. **Where it is read.** Where the timeline read it: the log directory's
   copies for an eval, and Claude Code's projects folder, Codex's folders
   and `~/.gemini`, in place, for a preview of the history, which reads
   only, as backfilling does. The raw records are never changed.
6. **What carries none.** ActivityWatch's events hold window titles and
   page addresses, which never leave (ADR 0016), and the record repo's
   notes and mistakes leave only as the annotations above, so their
   entries carry no record. A compaction carries none: a Codex
   `compacted` line and a Claude Code compaction summary retell or replay
   the steps before them, prompts and replies included, and a highlight
   of the compaction does not choose those steps. Nor does a copy of
   another session's step (a forked Claude session's copies, a Codex
   subagent's replay of its parent's history). A highlighted step whose record cannot be
   found (its file moved, or its line gone) carries none either; a file
   that cannot be read is counted in a warning, never named. A record is
   found by its line's number, so the line must still be the one the
   entry came from: its time (`timestamp`, or an Antigravity step's
   `created_at`) must be the entry's. A line with another time carries no
   record, and the lines are counted in a warning
   (`metadata_export_highlighted_lines_changed`), never named.
7. **Where it goes.** In `timeline.json`, each highlighted entry gets
   `record` after its other keys: the redacted part, a text, a list or a
   dictionary as the record holds it, or `null` when the export does not
   carry its words (rules 1, 6 and the line check above). No other entry
   has the key. The README says what `null` means, in a paragraph of its
   own: "A highlighted step has `record` set to null when this export
   does not carry its words: a step of another session that a highlight's
   stretch of time covers, which stays metadata only; a compaction, whose
   words retell other steps; a copy of another session's step; an
   attachment Claude Code added to a session (a CLAUDE.md it read, a
   file's contents, a task's output), unless it is a prompt you queued
   while the agent was busy; a step from ActivityWatch, or one of your
   notes or marked mistakes, whose words never leave this way; and a step
   whose raw record could not be read, or has changed since goodall's
   timeline read it. No step outside the highlights has a `record`." The
   README gives that paragraph whenever `--highlighted-records` was asked
   for, even when no highlighted step has a record. `--json` gives `counts.highlighted_records`, how many
   highlighted entries carry a record (0 when none were asked for). The
   evidence header names the tier by what it holds (`evidence-header.md`,
   rule 12): an export asked for the records with none to carry is the
   tier below's, and Terminal says so ("None of the highlighted steps has
   a record goodall could read, so this export holds no record."). The
   README says what a record is, and says what is not in the export of the
   steps outside the highlights only.
8. **What it cannot promise.** Redaction replaces what its patterns find.
   A record may name a person, a customer, a file or a project, and a
   tool's result may hold a whole file. The README says so beside the
   list of what is not in the export.

## What it reads

- **A preview**, when `--since <YYYY-MM-DD>`, `--until <YYYY-MM-DD>` or
  `--repo <folder>` is given. Goodall builds a preview timeline straight from Claude Code's
  projects folder (`$CLAUDE_CONFIG_DIR/projects`, or `~/.claude/projects`),
  read in place, in a temporary folder it deletes afterwards. With `--repo`
  (which may be given more than once) only the sessions that worked in
  those git repositories are read; without it, every session is. Only what
  happened from the start of the `--since` day, in this Mac's time zone,
  is kept. `--output <folder>` is required. New in rules version 2: a
  session goodall started itself (ADR 0038), such as a headless Claude
  Code asked to summarize a work block, is left out, because it is not the
  person's work. Goodall knows those sessions by their records in
  `goodall-started-sessions/` in this account's log directory, so an
  account with no log directory has none. When that folder exists but
  cannot be read, nothing is exported. Such a session is left out whole,
  even when a person went on working in it under the same id: its record
  does not say which part was theirs. A record
  counts only when the session's transcript bears it out, opening as
  goodall's own run does (headless, one prompt, tools off; see
  `docs/capture/claude-code-hooks.md`). A record could have been written by
  hand, and copying a work block trusts it no further, so a session whose
  transcript does not open that way is exported as the person's. What it
  cannot know: a person's own headless one-prompt run with tools off opens
  the same way, and is left out when a record names it.
  New in rules version 5: the Codex threads on this Mac are read too, in
  place from Codex's own folders (`$CODEX_HOME` and `~/.codex`), chosen as
  `goodall backfill` and `goodall report` choose them: a thread with a
  record since the start of the `--since` day and, with `--repo`, whose
  own folder is in a repository given or inside a folder given. Each is in
  no project (rule 3). A Codex subagent's replay of its parent's history
  is left out, because the parent's rollout file holds it already. Goodall
  never starts a Codex thread, so none is left out as goodall's own.
  New in rules version 6 (Beads `goodall-r6f9`): a preview also reads
  every Antigravity conversation in `~/.gemini`, in place, whatever
  `--repo` says. Antigravity keeps no folder for a conversation, so no
  repository can choose one; the README says so. Its steps since the
  `--since` day are entries with source `antigravity`, kind `entry`, no
  actor and an agent app from the folder that keeps it
  (`docs/attribution/timeline.md`, Antigravity rules). Nothing a step holds
  is read beyond its time and type.
  New in rules version 12 (Beads `goodall-4748`, the owner's request of
  2026-12-15): the setup page can leave Antigravity out of an export
  whole. No Antigravity conversation is then read, the README says the
  person left it out, and `timeline.json` carries
  `"antigravity_left_out": true`, a key that is absent otherwise.
  New in rules version 13 (Beads `goodall-4748`, the owner's comment of
  2026-12-15): the setup page can leave any agent app out whole, not only
  Antigravity. Nothing of an app left out is read. The README names each
  one, and `timeline.json` carries `"agent_apps_left_out"`, a list of
  `claude`, `antigravity` and `codex`, absent when none was left out.
  `"antigravity_left_out": true` is still written beside it when
  Antigravity is one of them.
  New in rules version 7 (Beads `goodall-ssh5`): `--until <YYYY-MM-DD>`
  ends the preview at the end of that day, in this Mac's time zone, as
  `goodall report --until` does, so `--since` and `--until` the same day
  export that day alone. An entry is kept when any part of it is between
  the start of the `--since` day and the end of the `--until` day, and a
  Codex thread is read when it has a record in that range. A `--since`
  later than the `--until` exports nothing and is a usage error (exit 2).
  Without `--until` the preview runs to the moment it is built, as before.
- **This eval's timeline** otherwise, built again first when it is missing
  or was built by other rules. The default folder is `exports/metadata` in
  the log directory; inside the log directory an export may go only in
  `exports/`. New in rules version 3: the timeline's entry for a session
  goodall started itself (source `goodall`, kind `goodall_started_session`;
  `docs/attribution/timeline.md`, record repo rule 3) is left out. ADR 0038
  keeps such a session out of every export, and the entry would still say
  when goodall fed a model part of the record. The session's own entries
  are not in the timeline at all.
  An agent briefing's entry (kind `agent_briefing`, record repo rule 4) is
  kept like a note's: when, its kind, its actor and the work block it was
  written in. Which work blocks and mistakes it quoted are pointers, so
  they are dropped with the rest, and its text and the path it was written
  to are never in the timeline. The briefing's record itself is not read:
  it quotes marked mistakes word for word, which leave only redacted and
  only when the person asks for them ("The tiers"), and `written_to` may
  hold the Mac account's name.
  `tests/export/test_export_metadata.py` fails if its text, its path or
  any id it names reaches the export.

Telemetry's account details are never exported. Claude Code puts the
person's email address (`user.email`), account id (`user.account_uuid`)
and organization id (`organization.id`) on every telemetry record. The
timeline does not read telemetry today, and whatever later carries it into
the timeline or an export drops those attributes at that point.
`test_telemetrys_account_details_appear_nowhere_in_an_eval_export` in
`tests/export/test_export_metadata.py` fails if any of them reaches the
export.

A work block's machine facts are never exported: the Mac's hostname, and
the macOS, goodall and Claude Code versions its record keeps. The export
reads a work block's times and end state and nothing else of it.
`test_a_work_blocks_machine_facts_appear_nowhere_in_an_eval_export_at_any_tier`
and its `_in_a_preview_export_` twin, in
`tests/export/test_export_metadata.py`, fail if any of them reaches an
export of any tier.

An export is never written inside Claude Code's own folder
(`$CLAUDE_CONFIG_DIR`, or `~/.claude`), in either mode, and, when this
account has an eval, never in its log directory outside `exports/`. A
destination that already holds files is refused unless an earlier
`goodall export metadata` made it, which goodall knows by the
`goodall-export.json` file it leaves there with `built_by` set to
`goodall export metadata` (a Scout export's folder has the same file, and
is refused). That folder is replaced whole: the earlier export is moved
aside, the new one moved in, and only then is the earlier one deleted.

A `--repo` folder may be the repository's main checkout, a worktree of it,
or a folder inside it: each is asked of git, and stands for the repository
git names.

When some records cannot be read, the export holds everything else, and
the command says how many problems it met, never which files: their names
hold project folder names and session ids. `goodall timeline --rebuild`
shows them, for an eval.

## The person's own activity

New in rules version 14 (Beads `goodall-cw4m.1`). A preview asked for
`--activity` (on the export wizard, when it asks; `MetadataExportRequest.activity`)
also holds the person's own activity from ActivityWatch. It is off unless
asked for. An eval's export already holds ActivityWatch's entries in
`entries` (`docs/attribution/timeline.md`), so the flag changes nothing
there. The code is `src/goodall/attribution/work_block_activity.py`, which
the setup page calls too (`activity_recorded_on_this_mac`), so the page
and the export add up the same time.

1. **Only inside work blocks, only in the days chosen.** It is read from
   the copies of ActivityWatch's data in the log directory local settings
   name, and counts only time inside an ended, recorded work block, from
   the start of the `--since` day to the end of the `--until` day in this
   Mac's time zone. Each event is cut to the work block and to the days.
   Copies made before `goodall-g2g` can hold window events from outside
   every work block; those stay out.
2. **Only which application, and when away.** It keeps which application
   was in front while the person was at the keyboard, and when they were
   away from it: a window was in front while ActivityWatch's AFK watcher
   said they were away, as `goodall report --json` counts it. Never a
   window title, a page address, a file path or a browser tab: only the
   window and AFK buckets are read, and a title is dropped as it is read.
   An application goodall does not list is `other_application`.
3. **`--repo` does not choose it.** An application in front belongs to no
   repository.
4. **It is never a step.** It is under `activity` in `timeline.json`, not
   in `entries`, so the count of steps and `highlighted_entries` stay the
   wizard's.
5. **None to hold changes nothing.** When goodall was never set up here,
   there are no copies, or no work block in the days holds a window in
   front, the export is the same, file for file, as one that did not
   ask, and the summary in Terminal says so.
6. **Its work blocks are listed.** The ended work blocks with time in the
   days, cut to the days, are the export's `work_blocks`, numbered as
   rule 2 says, and each entry names the one it started in. Without them
   a gap between work blocks would read as time away (the coordinator's
   default on `goodall-cw4m.1`, which the owner can reverse).

`timeline.json`'s `activity` is
`{"covers": "work_blocks_only", "days": [...], "spans": [...]}`. Each day
is `{"day", "work_block_seconds", "applications", "away_from_keyboard_seconds",
"not_watched_seconds"}`, `applications` a list of
`{"application", "seconds"}`, longest first; each part is rounded to the
second and `not_watched_seconds` is what is left, never below zero, as in
`goodall report --json`. Each span is `{"started_at", "duration_seconds",
"kind", "application", "work_block"}`: `kind` is `application_focus` or
`away_from_keyboard`, `application` is null for time away, and each span
is also cut at local midnight. `--json` gives `counts.activity_days`, 0
when the export holds none. The README says what the activity is, that
it covers only the work blocks while the agents' steps cover the whole of
the days chosen, and that time between work blocks will not be included
in this export. It does not say that time was not recorded: an
ActivityWatch copy can hold window events from outside every work block
(Beads `goodall-g2g`, "Decide: ActivityWatch copies hold window events
from outside every work block"), and the export leaves those out.

What it cannot know: whether the person was at this Mac outside a work
block, and what they did in an application it does not list.

## What it writes

- `timeline.json`: facts about the export (`format`, `made_by`, `made_at`,
  `made_from`, `goodall_version`, `rule_versions`, and `window`, or
  `highlights` and `highlighted_entries`, when the incident file marks
  the context the person chose),
  then `evidence` (the evidence header's parts), `notes_and_mistakes`
  when the export holds any ("The tiers"), `activity` when a preview
  holds the person's own activity ("The person's own activity"),
  `work_blocks`, `projects`, `sessions` and `entries`, a highlighted
  entry with its `record` in the tier that carries one ("The records of
  the highlighted steps").
- `README.md`: the evidence header first (`evidence-header.md`), which
  holds what the person entered for the export; then the notes and
  mistakes recorded at the time, when the export holds any; then which
  text the export holds and that it holds no other, what is in it, what is
  not, what it can still reveal, and every rule version.
- `goodall-export.json`: what made the folder, so a later export may
  replace it.

## The context window

From rules version 10 (goodall-5cxp), a window marks and cuts nothing.
The export holds the whole range chosen: every entry from every
application in the days and folders given, as it did before version 8.
The owner asked for this on 2026-12-13, after an export of one day held
10 of the day's 132 steps: the highlights and their context were taken
for the whole export. `timeline.json` still gives `window`, or
`highlights` as a list of `{"number", "window"}` in the highlights'
order (a highlight with no window has `"window": null`), and, with
highlights, `highlighted_entries`: how many of its entries the
highlights cover. A highlight of one step covers that entry; a range
covers every entry, from every application, from its first step's time
to its last's. Each entry is counted once. `--json` gives the same count
as `counts.highlighted_entries` (0 with no highlights), and the summary
in Terminal says it beside the count of all steps. Nothing warns of a
window any more, and the evidence header no longer counts what was
"left out" outside it. From rules version 16 the steps it counts are the
ones whose records the tier of the highlighted steps' records carries
("The records of the highlighted steps"). A highlight's context window
still chooses none: it marks the steps to look at around it.

What versions 8 and 9 did, for an export made by them:

New in rules version 8 (goodall-fxs6): when the incident file given with
`--incident` has a `[window]` (`evidence-header.md`), the export holds only
the entries that started inside it, from every application, both ends
kept, compared by the second. The window is applied after the timeline is
read and before anything is numbered, so `session-1` is the first session
with an entry inside the window, and nothing in the export says what was
outside but a count in the evidence header. `timeline.json` gives the
window as `window`, with `started_at` and `ended_at` cut to the minute in
UTC, or `null` for a side left open. A window that holds nothing stops the
export. Without a `[window]`, the export is what it was in version 7.

New in rules version 9 (goodall-q55e): an incident file of version 3 gives
several numbered highlights, each with a window of its own
(`evidence-header.md`). The export holds the entries that started inside
any of those windows, and `timeline.json` gives `highlights` in place of
`window`: a list of `{"number", "window"}`, in the highlights' order, each
window as above. When a highlight gives no window it shares the whole
range, so the export is not cut at all and gives no `highlights`; it
warns when other highlights did give a window.
The README's "In this evidence" then says what happened outside "the
windows shared" was left out, when there are two or more.

## The person's own words

New in rules version 4: with `--incident <file>`, the export holds the
words the person wrote in their incident file (what is claimed, the
environment, what was lost), after redaction policy version 0, in the
evidence header (`evidence-header.md`). From rules version 6 of that
header a highlight's note is among them. Unless notes and mistakes are
asked for ("The tiers"), they are the one text in the export, the README
and the summary say so, and they are there only because the person gave
the file. From rules version 11 the README says the export "opens with"
them, and no longer calls them an exception to an export of no text:
they are what the person means to be read first. Without `--incident`
the export holds no text anyone wrote, as before. The incident file's marked moment is used
to find an entry and is not itself exported: only the entry's time, kind,
tool, actor, application and the export's own session and project names
are.

## The rules

1. **Pointers are dropped.** No entry keeps its raw record's path, its line
   or its content block.
2. **Ids mean something only inside the export.** Work blocks are
   `work-block-1`, `work-block-2`, ... in the order they started. Sessions
   are `session-1`, ... and repositories `project-1`, ... in the order of
   their first entry. A session is a Claude session's transcript together
   with its subagents' transcripts, a Codex rollout file, or (from version
   4) an Antigravity conversation, its whole transcript and its chunks
   together; ActivityWatch's
   events and notes belong to no session. A subagent's transcript is
   anywhere under `<session id>/subagents/`, at any depth. An entry belongs
   to the work block it started in, if any.
3. **A project is a git repository.** A session's repository is found by
   the rules in `src/goodall/capture/session_repositories.py`: git is asked
   about the folder the session worked in, and a folder since removed is
   placed only by its path inside a repository already known. A session in
   a folder that is in no repository, one goodall cannot place, every
   Codex session and every Antigravity conversation are in no project
   (`null`).
4. **Times are cut to the minute, in UTC** (`2026-11-16T09:35Z`), for
   entries and work blocks alike. A duration is rounded to the second.
5. **An entry keeps only these**: `started_at`, `duration_seconds`,
   `actor`, `kind`, `category`, `tool`, `application`, `outcome`,
   `in_subagent`, `source`, `source_application`, and its `session`,
   `project` and `work_block`, and, from version 16, in the tier that
   carries them, a highlighted step's `record`. A work block keeps
   `started_at`, `ended_at`, `end_state` and (new in rules version 15, Beads `goodall-h78k`)
   `account_mode`: `dedicated` or `mixed`, the account mode it was
   recorded in (ADR 0021), so a reader can tell a work block recorded in a
   person's own account from one recorded in an eval account used for
   nothing else. A work block recorded before goodall wrote the account
   mode is `dedicated`, since every eval account was dedicated then, and
   one whose record holds any other value (only a hand-edited file can)
   is `null`.
6. **Every value is checked again before anything is written.** Each
   listed column must hold a value from its list in
   `src/goodall/attribution/timeline_entries.py`, each id must be one the
   export gave, and `end_state` and `account_mode` must be on their
   lists. One value off its list refuses the whole export, and the
   failure names the column, never the value. A note's or a mistake's
   `kind`, `actor` and `work_block` are checked the same way; its `text`
   is a value that is not from a list, and it has passed redaction, as a
   highlighted step's `record` has.

## What it cannot promise

- It is not a promise that nobody can tell who made it. The times and
  lengths of activity remain, and they show when and how long someone was
  at work, and with which tools and applications. Someone who knows other
  facts about a person may recognize them from those patterns. The README
  says so, and never calls the export "anonymous".
- A tool or an application goodall does not list appears as `other_tool`
  or `other_application`, and every MCP tool as `mcp_tool`, so the export
  cannot say which one it was.
- A session placed in the wrong repository is possible only for a folder
  that no longer exists and was a repository of its own inside another
  (see the traps in `session_repositories.py`).
- The days of the person's own activity are in this Mac's time zone, so
  beside the times in UTC they show how far that zone is from UTC. The
  README says so.

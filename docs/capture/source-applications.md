# Agent apps: what goodall copies, and what each record is known to lack

An agent app is a desktop or command-line program whose agent
sessions goodall captures. Applications that write the same files form an app family
(`GLOSSARY.md`). For every app family the baseline is the same (ADR 0019):
when a work block ends, goodall copies, byte for byte, each agent session
that has a record inside the work block, in the application's own layout.
Goodall reconstructs nothing, so what a record lacks stays lacking. This
page says what that is, one family at a time.

| App family | Agent apps | Copied to, in the log directory | Code |
| --- | --- | --- | --- |
| Claude | The Claude desktop app's Code tab; Claude Code in a terminal | `transcripts/`, `claude-config/` | `src/goodall/capture/claude_family.py` |
| Antigravity | The Antigravity desktop app; `agy`, its command-line tool; the Antigravity IDE | `gemini/` | `src/goodall/capture/antigravity_family.py` |
| Codex | The ChatGPT desktop app, which carries Codex; `codex`, its command-line tool | `codex/` | `src/goodall/capture/codex_family.py` |

Copying is one half. For an app family's agent sessions to be in the
timeline too, a module turns its copies into entries
(`docs/attribution/timeline.md`). The Claude family and the Codex family have one. The Antigravity
family (`goodall-fs9.36`) does not yet: its agent sessions are copied but are not in the timeline.
A preview timeline, which `goodall report` and the metadata export's preview build from the
person's own folders, reads Antigravity's conversations coarsely in place: one entry per step,
with no actor (`goodall-r6f9`, `docs/attribution/timeline.md`).

## What is built for each app family

One row for each feature, across every seat's area. Each seat keeps its own
rows true, in the same change as the behavior (a seat that adds a feature for
one family edits its row here). `tests/repository/test_source_application_table.py`
holds the table to the code: every app family in `APP_FAMILIES` has a column,
every cell says `built`, `not built` with the issue that will build it, or
`not applicable`, every seat is a real one, and every file named in the last
column exists. It cannot tell whether a cell is true, so a seat that changes
behavior reads its rows. A feature with no row is not yet counted: add one.

| Feature | Seat | Claude | Antigravity | Codex | Code |
| --- | --- | --- | --- | --- | --- |
| Copy of each agent session inside a work block | capture | built | built | built | `src/goodall/capture/agent_session_copies.py` |
| Hooks that gate prompts outside a work block | capture | built | built | built | `src/goodall/capture/hook.py`, `src/goodall/capture/antigravity_hook.py`, `src/goodall/capture/codex_hook.py` |
| Telemetry receiver | capture | built | not applicable | not applicable | `src/goodall/capture/telemetry_receiver.py` |
| Entries in the timeline | attribution-and-export | built | not built (`goodall-fs9.36`) | built | `src/goodall/attribution/timeline_claude.py`, `src/goodall/attribution/timeline_codex.py` |
| Actor labels | attribution-and-export | built | not built (`goodall-fs9.36`) | built | `src/goodall/attribution/actor_labels.py`, `src/goodall/attribution/actor_labels_codex.py` |
| Work-block summary of its sessions | attribution-and-export | built | not built (`goodall-fs9.36`) | built | `src/goodall/attribution/work_block_summary.py` |
| Preview report from the application's own folder | analysis | built | built | built | `src/goodall/analysis/report_command.py`, `src/goodall/attribution/timeline_preview_antigravity.py` |
| Backfill inventory (`goodall backfill --dry-run`) | capture | built | built | built | `src/goodall/capture/backfill_inventory.py` |
| Doctor check that its hooks are installed | setup-and-surfaces | built | built | not built (`goodall-fs9.46`) | `src/goodall/setup/claude_code_checks.py`, `src/goodall/setup/antigravity_checks.py` |

Goodall writes copies only into real folders of the log directory. A
folder inside it that is a symbolic link, such as `transcripts/` pointing
somewhere else, is refused at every depth: copying stops with a warning
naming the link, and `goodall delete` deletes nothing until it is gone. The
log directory itself may be a link.

## The Claude family

Both agent apps write the same files in Claude Code's config
folder, `~/.claude` unless `CLAUDE_CONFIG_DIR` names another:
`projects/<project folder>/<session id>.jsonl`, one JSON record on each
line, with a folder `<session id>/` beside it for subagent transcripts
(`subagents/`), tool results (`tool-results/`) and a few small files. What
goodall copies, and where, is listed at the top of
`src/goodall/capture/claude_family.py`.

The structure below was observed in the development account on 2026-11-26:
key names, record types and counts only, never content. 333 session files
held 485,685 records, dated from July to November 2026.

- **Which application wrote a record** is in its `entrypoint` field. The
  values seen were `claude-desktop`, `cli` and `sdk-cli`. Goodall copies
  all alike and reads the field nowhere.
- **When a record was written** is in its top-level `timestamp`, in UTC to
  the millisecond. This is the only field goodall reads when it decides
  whether an agent session belongs to a work block.

### What compaction does to the session file

Tested by hand on 2026-12-16 with Claude Code 2.1.326, in an interactive
session in a throwaway project: four prompts that each used a tool, then
`/compact`, then one more prompt (`goodall-fs9.10`).

- **The file is appended to.** It kept its inode, grew from 95 records to
  119, and the 405,239 bytes it held before were a byte-for-byte prefix of
  it afterwards. The prompt after compaction appended to the same file in
  the same way. No new session file appeared, and the session id did not
  change.
- **Every earlier record stays on disk.** Compaction changes only what the
  model is sent next, not what is kept.
- **What compaction adds:** a `system` record with subtype
  `compact_boundary`, whose `parentUuid` is null and whose
  `logicalParentUuid` names the last record before it. Its
  `compactMetadata` holds the `trigger` (`manual`), token counts, and the
  ids of the earlier records kept in the model's context. Then a `user`
  record with `isCompactSummary: true` and `isVisibleInTranscriptOnly:
  true` that holds the summary; the `/compact` command and its output as
  `user` records, one of them marked `repeatsCompactSummary`; and
  `attachment` records for the context loaded again. Bookkeeping lines
  without a `uuid` (`last-prompt`, `mode` and others) are written too, as
  on any turn.
- **Hooks:** `PreCompact` fired with `trigger: "manual"`, then
  `SessionStart` with `source: "compact"`, then `PostCompact`, which
  carries the summary's text. All named the same session id and file.

What it means for goodall's copy: compaction is not a reason for a session
file to shrink, so a copy taken before it is the start of the copy taken
after it. The rule that keeps an earlier copy when the new one does not
begin with it (`src/goodall/capture/verbatim_copies.py`) is still needed
for edits and other rewrites, and compaction should never trigger it.
Automatic compaction was not tested. A reader that follows `parentUuid`
from the last record back to the first stops at the boundary. To read the
whole agent session, read the file in order, or follow
`logicalParentUuid` across the boundary.

### What the Claude record is known to lack

- **A time on every record.** Most record types carry no `timestamp`:
  titles, modes, file-history snapshots and other bookkeeping lines. The
  `user`, `assistant`, `attachment` and `system` records all carry one.
  A record without one cannot be placed in time except by its position in
  the file, and does not count when goodall decides whether an agent
  session belongs to a work block.
- **The application on every record.** `entrypoint` is present on the
  `user`, `assistant`, `attachment` and `system` records and on no other
  type, about half of all records.
- **The model's reasoning in full, possibly.** `thinking` blocks are in the
  record with a `signature`. Whether their text is the model's full
  reasoning or a summary of it was not checked, and may differ by model
  and version.
- **The system prompt and tool definitions, possibly.** Record types named
  `api-request`, `api-request-shape` and `api-request-blob` were seen;
  their content was not read. Until someone checks with a synthetic
  session, treat the system prompt and the tool definitions as not known
  to be in the record.
- **The memory Claude Code loaded by itself.** Claude Code reads a
  project's memory index into a conversation without a tool call, and
  that leaves nothing in the transcript: of 24 conversations that used no
  tool on memory, 23 held none of its text (counted in one account on
  2026-12-04). Goodall does not copy a project's memory, because every
  Claude session in the project shares it (ADR 0034). What an agent read
  from memory or wrote to it with a tool is in the transcript, and an
  edit's earlier text is in the file-edit backups. That Claude Code loads
  the whole index and nothing else from memory has not been tested by
  hand.
- **Anything written after the copy.** Goodall copies when the work block
  ends. An agent still working after `goodall stop` writes records the
  copy does not hold. They are copied only if the agent session also has a
  record inside a later work block, because the whole file is copied again
  then.
- **Files Claude Code removed before the work block ended.** Claude Code
  deletes old session files by its own retention setting. A work block
  ends within hours, so this matters only for a session file from long
  before that is still being added to.
- **Sessions that are not on this Mac.** Cowork and plain chat in the
  Claude desktop app, and Claude Code sessions run in the cloud, are kept
  in the person's Claude account. Goodall makes no network calls and holds
  no credentials, so it does not capture them (ADR 0019).
- **What the person saw and did outside the agent session.** Which human
  actions a transcript can and cannot show is in
  `docs/attribution/human-action-rules.md`.

What only Claude Code adds on top of the baseline, through its hooks: the
prompt gate and heartbeats (`docs/capture/claude-code-hooks.md`), and telemetry
(ADR 0002). None of them is needed for an agent session to be copied.

## The Antigravity family

Google's agent for Gemini models, in three agent apps: the
Antigravity desktop app, `agy` (which replaced Gemini CLI in 2026), and
the Antigravity IDE. Each keeps its own folder in `~/.gemini`
(`antigravity/`, `antigravity-cli/`, `antigravity-ide/`), laid out the same
way, and goodall copies a conversation's places from each folder into
`gemini/` in the log directory at the same paths: its folder
`brain/<conversation id>/`, its database `conversations/<conversation
id>.db`, and its title `annotations/<conversation id>.pbtxt`. Nothing else
in `~/.gemini` is read; the list is at the top of
`src/goodall/capture/antigravity_family.py`.

The structure below was observed in the development account on 2026-12-01,
Antigravity app 2.35.2: key names, record types and counts only, never
content. Two conversations held 175 steps.

- **The transcript** is `brain/<id>/.system_generated/logs/transcript_full.jsonl`,
  one step per line. Every step has `step_index`, `source` (`USER_EXPLICIT`,
  `MODEL`, `SYSTEM`), `type` (`USER_INPUT`, `PLANNER_RESPONSE`, `GENERIC`,
  `SYSTEM_MESSAGE`, `ERROR_MESSAGE`), `status` and `created_at`. Model steps
  may carry `content`, `thinking`, `tool_calls` (each a `name` and `args`)
  and token counts. `transcript.jsonl` beside it is a shortened form, and
  `chunks/` holds both again in numbered pieces.
- **When a step was written** is its `created_at`, in UTC to the whole
  second. It is the only field goodall reads when it decides whether a
  conversation belongs to a work block, from the whole transcript and from
  its chunks, because `agy` writes the whole transcript only after a turn
  ends.
- **The chunks are one stream cut into pieces.** Every piece of
  `chunks/transcript_full/` but the last is 102400 bytes, named with eight digits
  (`00000000.jsonl`), and joined in name order they equal
  `transcript_full.jsonl` byte for byte (seen 2026-12-17). A cut can fall in
  the middle of a step, or of a character, so goodall joins the chunks'
  bytes before it splits them into lines. When any chunk was changed at or
  after a work block began, all of them are read, since a step inside it
  may begin in an earlier chunk. A last chunk that does not end in a
  newline was copied mid-write, and its tail is not a step. The copies are
  the chunk files as they are.

### What the Antigravity record is known to lack

- **The system prompt and the instruction files.** Neither is in the
  transcript, although the agent follows `AGENTS.md` and `GEMINI.md`
  (spike of 2026-11-26).
- **An interrupted turn**, beyond the person's prompt: there is no event
  saying it was stopped.
- **Times finer than a second.** Steps written in the same second cannot
  be ordered by time, only by `step_index`.
- **Pasted images inline.** A pasted image is a path into
  `brain/<id>/.user_uploaded/`; goodall copies that folder with the rest.
- **A database known to open.** The SQLite database is copied byte for
  byte while Antigravity may be writing it, and Antigravity rewrites it in
  place, so each later copy usually keeps the earlier one aside in
  `superseded-gemini/`. Whether the transcript holds everything the
  database does has not been checked.
- **A prompt gate that cannot fail.** Goodall's Antigravity hooks refuse a
  prompt sent outside a work block ([antigravity-hooks.md](antigravity-hooks.md)),
  but while goodall cannot run, or the hooks-off file exists, every prompt
  goes through unrecorded. The same holds for Claude Code (ADR 0046). A refused prompt also stays
  in the conversation, and Gemini reads it with the next one let through.
- **Conversations begun outside a work block.** A refused prompt still
  makes a conversation: its transcript holds the prompt and the refusal,
  and when it is a new conversation's first prompt, Antigravity sends it
  to Google for a title (spike of 2026-12-01). Goodall copies a
  conversation only when one of its steps falls in a work block, so such
  a conversation stays in `~/.gemini` and is not copied. On 2026-12-07,
  in the first dedicated eval account, a new conversation database
  appeared three minutes before a work block began and was not copied. A
  prompt refused by the gate is the likely cause, but this was not
  confirmed: the app may have made the file with no prompt, or a prompt
  may have gone through while the gate failed open.
- **Anything written after the copy**, and **conversations kept only in
  the person's Google account**, as for the Claude family.

## The Codex family

OpenAI's agent, in two agent apps: the ChatGPT desktop app, which
carries Codex, and `codex`, its command-line tool. Codex calls an agent
session a thread. Both keep a thread as rollout files in Codex's folder,
`~/.codex` unless `CODEX_HOME` names another, and goodall copies a
thread's rollout files into `codex/` in the log directory at the same
paths. Goodall opens no other file in Codex's folder, though it lists the
names under `sessions/` and `archived_sessions/`; what is left out, and
why, is at the top of `src/goodall/capture/codex_family.py`.

A rollout file is as private as a transcript. It holds the prompts, what
the model answered, and the output of every shell command and tool, which
can include a secret a command printed, such as environment variables. Its
first record, `session_meta`, holds the working directory, the ids of the
signed-in user and account (`creator_user_id`, `creator_account_id`), and
the repository's remote address (`git.repository_url`), which holds a
token when the remote was set up with one in its address. Goodall copies
all of it as it is.

The structure below was observed in the development account on 2026-12-03,
codex-cli 0.171.0-alpha.13.2 as the ChatGPT app 26.1120 carries it: key
names, record types and counts only, never content. Five threads, all
started by script (`codex exec`), held 291 records. What was run, and what
was read in Codex's source instead, is in Beads memory
(`bd memories codex`).

- **A rollout file** is
  `sessions/<yyyy>/<mm>/<dd>/rollout-<moment>-<thread id>.jsonl`, one record
  per line, appended to as the thread runs. Continuing a thread on a later
  day appends to the same file, in the folder of the day it began.
- **Archiving a thread** moves its file, name and modification time
  unchanged, to `archived_sessions/`, which has no folders inside. A thread
  copied before and after it was archived therefore has two copies, one in
  each place.
- **A compressed rollout file.** A job Codex runs when it starts
  compresses each rollout file nothing has written to for seven days, to
  `rollout-….jsonl.zst` (zstd), keeping its modification time. Before it
  appends to such a file it uncompresses it; the bytes that were there
  come back the same. A thread used inside a work block is therefore
  uncompressed when the work block ends.
- **A reverted thread** has a second rollout file, named
  `rollout-<moment>-<thread id>_<rollout id>.jsonl` (from Codex's source;
  not seen). Goodall takes every file that carries the thread's id as the
  thread.
- **When a record was written** is its top-level `timestamp`, in UTC to
  the millisecond. Every record has one. It is the only field goodall
  reads when it decides whether a thread belongs to a work block.
- **What a record is** is its `type`: `session_meta`, `turn_context`,
  `response_item`, `event_msg`, `token_usage_record` or `world_state`, with
  the rest in `payload`. `session_meta` says which application started the
  thread, in `originator` and `source` (`codex_exec` with `exec`, and
  `codex-tui` with `vscode`, and `Codex Desktop` with `vscode`, were seen). Goodall copies all alike and
  reads those fields nowhere.

### What the Codex record is known to lack

- **The model's reasoning.** A `reasoning` record holds `encrypted_content`
  and a `summary`, and the summary was empty in every record seen. The
  reasoning itself cannot be read from the record.
- **A compressed file, on Python before 3.14.** Python reads zstd with
  the standard library only from 3.14 (`compression.zstd`), goodall
  requires 3.12, and it adds no package for this (`goodall-fs9.44`).
  Where the Python goodall runs on has that module, a compressed rollout
  file is read and dated by its records, as an uncompressed one is, and
  its copy is still the compressed file, byte for byte. Where it does not,
  or where a compressed file cannot be decompressed (cut short or
  damaged), that file never shows that a thread belongs to a work block.
  - Last changed before the work block began, the file holds nothing from
    it, and is left out.
  - Last changed since, goodall cannot tell. If no other file of the
    thread has a record inside the work block, the thread is not copied.
    Goodall says so at every `goodall start`, `stop` and `status`.
  - This happens when a copy has waited more than a week, or when
    something touched or restored the file. Goodall does not trust the
    file's time alone, because copying on it could record work done
    outside a work block.
  - A thread that has a record inside the work block in a file goodall
    can read is copied whole, its compressed files included.
  - Among the copies, `goodall delete` passes over a compressed file it
    cannot read when it works out which work blocks a thread belongs to.
- **A thread kept in two Codex folders, twice.** When `CODEX_HOME` and
  `~/.codex` both hold a thread, goodall copies it from the folder where
  it was changed last.
- **A Codex folder goodall was not told of.** When the application ran
  with `CODEX_HOME` set and goodall runs without it, from the menu bar
  icon for example, that folder is not searched and nothing says so
  (`goodall-fs9.46`). The command-line tool honors `CODEX_HOME`: on
  2026-12-17 (codex-cli 0.177.1) it wrote its rollout file and every
  database under that folder and nothing in `~/.codex`. Whether the
  desktop app does was not checked. An app opened from the Finder or the
  Dock does not get a variable set in a terminal.
- **The earlier part of a forked thread.** A thread a person forks
  (`codex fork`, or `codex exec fork`) gets a rollout file of its own that
  holds only what happened after the fork. Its `session_meta` names the
  thread it came from (`forked_from_id`) and the part of that thread's
  rollout file it carries on from (`history_base`: the thread's id, an
  ordinal and a byte offset), and its records' `ordinal`s carry on from
  there. The other thread's file is left unchanged. Seen on 2026-12-17
  with codex-cli 0.177.1 (the full findings are in Beads memory as
  `codex-fork-and-codex-home-2026-12-17`). So a fork's copy alone does not
  show how the thread began: the other thread is copied only if it has a
  record of its own inside the work block (`goodall-fs9.55`). A subagent is
  different: its file repeats its parent's history at the top (seen
  2026-12-07).
- **Everything Codex keeps outside rollout files**: thread names, the
  prompt history, shell snapshots and its SQLite databases
  (`goodall-fs9.45`). Codex's source calls the databases rebuildable from
  the rollout files.
- **A prompt gate that nothing installs yet.** `goodall hook codex <event>` is built: it
  refuses a Codex prompt sent outside a work block and records heartbeats
  that name the thread ([codex-hooks.md](codex-hooks.md)). Nothing installs
  it yet, and Codex skips a hook it has not been told to trust, so until
  `goodall onboard` installs and trusts it (`goodall-kobt`), goodall does
  not refuse a Codex prompt sent outside a work block. A thread used only
  outside work blocks is not copied. A thread also used
  inside one is copied whole. A work block's record lists, under
  `codex_thread_ids`, the threads that had a record inside it when it
  ended, found then because Codex tells goodall nothing while it runs.
- **A reverted thread, not seen.** Every other case has been seen: the
  desktop window and its subagents in real use (2026-12-05 and
  2026-12-07), a fork and `CODEX_HOME` by script (2026-12-17). Reverting a
  thread in the app is a test for a person (`goodall-fs9.56`).
- **Anything written after the copy**, and **tasks run in Codex's cloud**,
  as for the Claude family.

## The OpenCode family, read from source and not yet observed

OpenCode runs open-weight models and closed ones alike, in two agent
apps: `opencode`, its command-line tool with a terminal interface, and
its desktop app. Goodall does not read or copy it yet (epic
`goodall-bt79`), so it has no column in the table above. Everything in
this section was read in OpenCode's source at tag `v2.5.1` (2026-12-09,
repository `anomalyco/opencode`) on 2026-12-15, and none of it has been
seen on a real install. Key names, table names and counts only, never
content. The file of each finding, and what only a real install can
confirm (`goodall-bt79.7`), are in Beads memory
(`bd memories opencode`).

Unlike every other family, OpenCode keeps its agent sessions as rows in
one live SQLite database, not as files of JSON lines. How goodall keeps a
verbatim copy of rows is a decision still to make (`goodall-bt79.2`).

- **Where.** `opencode.db` in `$XDG_DATA_HOME/opencode`, else
  `~/.local/share/opencode`, on macOS too
  (`packages/cli/src/database-path.ts`,
  `packages/util/src/global-roots.ts`). `OPENCODE_DB` names another file.
  A build from a release channel other than the usual ones writes
  `opencode-<channel>.db`, and one built from source `opencode-local.db`.
  `opencode debug paths db` prints the path; 2.x has no `opencode db`.
- **One database for both apps.** The desktop app is an Electron app
  that runs the bundled command-line tool's background service, which
  writes the same `opencode.db` (inferred from
  `packages/desktop/src/main/service/`). Its own `drafts.sqlite` holds
  only the window's state.
- **How it is written.** WAL journal mode, `busy_timeout` 5000 ms, the
  database and its `-wal` and `-shm` files readable by their owner alone
  (`packages/core/src/database/database.ts`). Only the server process
  writes. A reader must open it read-only and expect the newest rows to
  be in the `-wal` file.
- **The tables of an agent session** (`packages/core/src/session/sql.ts`):
  `session_v2` (one row per agent session, with `directory`,
  `project_id`, `parent_id` for a subagent's session, `model`, running
  token and cost totals, and `time_*` columns), `session_message` (`type`,
  `seq` and a JSON `data` column), and `session_part` (`type`, `call_id`,
  `ordinal` and a JSON `data` column). Beside them: `session_inbox`
  (prompts waiting to be delivered), `event` and `event_sequence` (a
  lasting event log per session), `permission` (approvals given for
  always), `project`, `blob` and the `instruction_*` tables. A new
  database has 31 tables, and 75 migrations bring an older one up to date,
  recorded in a `migration` table.
- **A message's `type`** is one of `user`, `assistant`, `system`,
  `synthetic`, `skill`, `shell`, `compaction`, `idle`, `agent-switched`,
  `model-switched` and `location-switched`. A part's `type` is `text`,
  `reasoning` or `tool`. An assistant message's parts are in
  `session_part`, or, in a row converted from 1.x and not yet moved,
  inline in the message's `data.content`: a reader handles both.
- **When.** Every time is an integer of milliseconds since 1970 (UTC):
  `time_created` and `time_updated` columns on every row, and inside the
  JSON `time.created`, plus `firstToken`, `streamed` and `completed` on an
  assistant message and `created`, `ran` and `completed` on a tool call.
- **Which model.** `data.model`, with keys `id`, `providerID` and
  sometimes `variant`, on each assistant message, and the same shape in
  `session_v2.model`. A model changed partway is a `model-switched`
  message.
- **Which folder.** `session_v2.directory`, an absolute path, with
  `path` relative to the project and `project_id` leading to
  `project.worktree`. A move partway is a `location-switched` message.
- **A tool call** is a `tool` part whose `state` is `streaming`,
  `running`, `completed` (with `content`) or `error` (with `error.type`
  and `error.message`).
- **A refused tool call.** A deny rule, or a refusal with feedback, ends
  the tool call with `error.type` `permission.rejected`. A plain decline
  ends it with `error.type` `aborted` and interrupts the reply. The
  request for permission and the person's answer are never stored.
- **An interrupted reply.** The assistant message gets `finish` `error`
  and `error.type` `aborted`, unfinished tool calls end in `aborted` too,
  an `idle` message with `outcome` `interrupted` follows, and
  `session_v2.idle_outcome` says the same. `opencode run` on Ctrl-C
  interrupts the session this way, with its subagents' sessions.
- **1.x data.** An upgraded database keeps the 1.x tables (`session`,
  `message`, `part`, `todo`), never dropped, and a conversion copies them
  into the 2.x tables (`packages/core/src/database/v1-migration.bun.ts`).
  No code at the tag reads the older JSON files under
  `~/.local/share/opencode/storage/`, or deletes them.
- **Export.** `opencode session export` prints one session as
  `{info, messages}` in the shape OpenCode's server gives, not its rows,
  and leaves out unfinished messages. It is not a verbatim copy.

### What the OpenCode record is known to lack

From the source alone, to be checked on a real install:

- **A plain decline told apart from Ctrl-C.** Both are `error.type`
  `aborted`, and only the message's words differ.
- **Permission requests and answers.** They are events OpenCode never
  stores; a refusal shows only in the tool call's error.
- **A prompt cancelled before it was delivered.** It stays a
  `session_inbox` row and never becomes a message.
- **A 1.x message or part that failed to convert.** It is left out of
  the 2.x tables with a warning in OpenCode's log alone. The 1.x row is
  still in the 1.x tables.
- **History from early 2.x pre-releases.** Four migrations emptied
  `session_message` and `event` outright.
- **A deleted session's event log**, deleted with it.
- **A prompt gate.** A plugin's `session` `prompt` hook runs before a
  prompt is accepted (`packages/core/src/session/prompt.ts`), and one that
  throws stops the prompt from being stored or sent. So it could refuse a
  prompt, but as an error, not a refusal OpenCode names; what the person
  then sees is unknown. A plugin written for 1.x hooks (`chat.message`,
  `event`) is ignored without a word (`packages/plugin/src/promise/adapter.ts`).
- **Asking, in `opencode run`.** A permission set to `ask` is refused at
  once with feedback to the model, and the run goes on.

## Deleting what one work block captured

`goodall delete <work block id>` shows what deleting that work block's
captured data would remove, as kinds and counts, and changes nothing; add
`--delete-captured-data` to delete it (ADR 0021). Files are removed whole and
never edited, so what remains is still verbatim. Per kind:

- **Agent sessions.** Each one with a record inside the work block (read
  from goodall's copies, from the work block's own list of Claude sessions,
  and from the application itself when its copy is still waiting) loses all
  its copies: transcript, session folder, file-edit backups and earlier
  copies kept aside. A transcript is never cut, so one that also has records
  inside another work block is deleted all the same, and that work block is
  named in the output and in the deleted work block record. Each one is
  listed in `transcript-sync/deleted-agent-sessions.json` and never copied
  again, even when used in a later work block. A session goodall started
  itself is never one of them: the next point covers it.
- **Sessions goodall started** (such as a summary of a work block;
  `docs/capture/claude-code-hooks.md`), for either of two reasons. One is
  about the work block: it is found by the `work_block_id` in its record
  in `goodall-started-sessions/`. Or you resumed it and worked in it
  during the work block, whatever it is about: the work block's record
  lists it among its Claude sessions, because your work there left
  heartbeats. One that goodall only ran during the work block, about
  another work block or about none, is left. Each loses all its copies in
  `goodall-started-session-copies/`, earlier copies kept aside included,
  and its note that it is still to be copied, and is listed as never to be
  copied again, so a session still running cannot copy itself back, and a
  later work block you resume it in does not copy it. As with any agent
  session, it is deleted whole, and every other work block you worked in
  it during is named in the output and in the deleted work block record. Its
  record stays, so that a session still running is still known as
  goodall's, and copying a work block still leaves it out. In `--json` they
  are listed in `goodall_started_sessions`, and their kind is
  `goodall_started_session_copies`.
- **Telemetry**, **heartbeats** and goodall's bookkeeping about the work
  block, all named after its id, and the pause (`goodall pause`) when it
  names this work block, so the next `goodall start` continues nothing.
- **What is derived from every transcript**, each deleted whole and listed
  with the command that builds it again from the raw records left: the
  Scout export in `exports/scout` (`goodall export scout`), the timeline
  in `timeline/` (`goodall timeline`; the next `goodall stop` builds it
  too), and each factual analysis layer's database in `analyses/<layer>/`
  (`goodall analyze <layer>`, named for each layer found;
  `docs/analysis/analysis-layers.md`). In `--json`, each entry of `kinds`
  carries that command as `rebuild_command`, which is null for a kind that
  cannot be built again; for the `analysis_layers` kind it is
  `goodall analyze <name>`.
- **Runs of a judgmental analysis layer about this work block alone**, such
  as the model-written work block summaries of it: each run folder in
  `analyses/<layer>/` whose database names this work block in its metadata
  is deleted whole. They cannot be built again. In `--json` their kind is
  `judgmental_analysis_runs` (`docs/analysis/analysis-layers.md`, "When a
  work block is deleted").
- **The record repo.** The work block's record is replaced by a deleted work
  block (`docs/capture/record-schemas.md`) and its fixes are removed, in one commit.
  Git history is left alone. A later work block that names this one in
  `continues_work_block_id` keeps its record as it is; the id it names is now
  the deleted work block's.

Afterwards the commands that take a work block's id say that it was
deleted, and exit 1: `goodall timeline <id>` shows nothing of it, and
`goodall fixblock <id>` records nothing. `goodall delete <id>` says it was
already deleted and exits 0, because nothing is left to do. A later
`goodall stop` or `goodall timeline --rebuild` passes over the deleted work
block without a warning.

Left in place, and said so in the output with a next step:

- **The application's own files.** Goodall never changes them. To remove an
  agent session from the Mac altogether, delete it in the application.
- **Copies an earlier goodall made of what every Claude session shares**:
  the prompt history (`history.jsonl`) and project memory. Goodall stopped
  copying both on 2026-12-04 (ADR 0034), so only a log directory from
  before holds them. Deleting them would delete other work blocks'
  records, and they may hold the deleted sessions' prompts. Nothing in
  goodall reads them; a person who wants them gone deletes them by hand.
- **ActivityWatch's copies**, each of which covers the stretch between two
  copies whatever work blocks fell in it, so goodall cannot tell which part
  is this work block's.
- **Every other run of a judgmental analysis layer**, about no one work
  block or about another. Each run is kept because it cannot be built
  again (ADR 0026), and it may hold rows about this work block among the
  rest; taking those out is not built yet (`goodall-acp.10.3`). A person
  who wants them gone deletes them by hand.
- **Notes** that name the work block (and journal entries and
  interventions written before notes replaced them): they are the person's
  own writing. A note is never edited: to correct the record, add a new
  note with `goodall annotate`.
- **Agent briefing records** (`agent-briefings/`,
  `docs/capture/agent-briefings.md`) whose `work_block_ids` names the work
  block, because each quotes its marked mistakes. A briefing records what
  your agents were told (ADR 0039), and the mistakes it quotes stay in the
  record repo too, so deleting it would lose that record and leave the text.
  The output counts them, in `--json` as the kind `agent_briefings_left`.
  The file each was written to (its `written_to`), outside the record repo,
  and whatever your agents did with it are left as well. A person who wants
  one gone deletes its record, and that file, by hand; its text stays in
  the record repo's git history.

It refuses the active work block (stop it first), and deletes nothing when
it cannot read everything it needs to tell what belongs to the work block,
a record of a session goodall started included.

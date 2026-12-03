# Source applications: what goodall copies, and what each record is known to lack

A source application is an application whose agent sessions goodall
captures. Applications that write the same files form an app family
(`GLOSSARY.md`). For every app family the baseline is the same (ADR 0019):
when a work block ends, goodall copies, byte for byte, each agent session
that has a record inside the work block, in the application's own layout.
Goodall reconstructs nothing, so what a record lacks stays lacking. This
page says what that is, one family at a time.

| App family | Source applications | Copied to, in the log directory | Code |
| --- | --- | --- | --- |
| Claude | The Claude desktop app's Code tab; Claude Code in a terminal | `transcripts/`, `claude-config/` | `src/goodall/capture/claude_family.py` |
| Antigravity | The Antigravity desktop app; `agy`, its command-line tool; the Antigravity IDE | `gemini/` | `src/goodall/capture/antigravity_family.py` |

The Codex family (`goodall-fs9.25`) is not built yet. It adds a row here
and a section below, and a module that turns its copies into timeline
entries (`docs/attribution/timeline.md`). The Antigravity family has no such module
yet (`goodall-fs9.36`): its conversations are copied but are not in the
timeline.

## The Claude family

Both source applications write the same files in Claude Code's config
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

Google's agent for Gemini models, in three source applications: the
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
  but Antigravity lets a prompt through whenever a hook fails or times out,
  so a goodall that cannot run gates nothing. A refused prompt also stays
  in the conversation, and Gemini reads it with the next one let through.
- **Anything written after the copy**, and **conversations kept only in
  the person's Google account**, as for the Claude family.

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
  again, even when used in a later work block.
- **Telemetry**, **heartbeats** and goodall's bookkeeping about the work
  block, all named after its id, and the pause (`goodall pause`) when it
  names this work block, so the next `goodall start` continues nothing.
- **What is derived from every transcript**, each deleted whole and listed
  with the command that builds it again from the raw records left: the
  Scout export in `exports/scout` (`goodall export scout`), and the timeline
  in `timeline/` (`goodall timeline`; the next `goodall stop` builds it
  too). In `--json`, each entry of `kinds` carries that command as
  `rebuild_command`, which is null for a kind that cannot be built again.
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
- **Copies every agent session shares**: the Claude family's prompt history
  (`history.jsonl`) and project memory. Deleting them would delete other
  work blocks' records, and they hold the deleted sessions' prompts too, so
  the next work block that copies any Claude session copies them back from
  Claude Code's own files. A deletion therefore does not fully stick for
  these unless the person also removes those lines in Claude Code's files.
- **ActivityWatch's copies**, each of which covers the stretch between two
  copies whatever work blocks fell in it, so goodall cannot tell which part
  is this work block's.
- **Notes** that name the work block (and journal entries and
  interventions written before notes replaced them): they are the person's
  own writing. A note is never edited: to correct the record, add a new
  note with `goodall annotate`.

It refuses the active work block (stop it first), and deletes nothing when
it cannot read everything it needs to tell what belongs to the work block.

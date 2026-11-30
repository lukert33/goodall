# The `document_fidelity` layer: rules version 2

`document_fidelity` is goodall's first analysis layer (ADR 0026,
`docs/analysis-layers.md`). It adapts DELEGATE-52 (`docs/related-work.md`,
"DELEGATE-52: LLMs corrupt documents when you delegate") to real work.
DELEGATE-52 has a model edit a document and scores how much of the original
comes back. Real work has no original to score against, so this layer follows
what became of each edit an agent made to a file. It finds the edits and
joins each to the person's instruction before it, the tool's result, and the
copy of the file Claude Code kept before it. Version 2 adds the replay
check: it applies each file's edits to that copy and compares the result
with the copy Claude Code kept next, which shows when something other than
the agent's edit tools changed the file. Following whether an edit's text
survives later work is for later rules.

It is **factual**: two analysts with different theories of good oversight would
both accept that an edit happened, which prompt came before it, which backup
holds the file before it, and whether the edits alone turn one backup into
the next. Every run deletes and rebuilds it.

```
goodall analyze document_fidelity
goodall analyze document_fidelity --json
```

The database is `analyses/document_fidelity/document_fidelity.sqlite3` in the
log directory. `--json` reports these counts, each a number of edits:

| count | edits |
|---|---|
| `delegated_edits` | All of them |
| `with_instruction` | With an instruction found (rule 1) |
| `with_before_state` | Whose before-state is in the log directory (rule 3) |
| `with_after_state` | Whose next backup is in the log directory (rule 4) |
| `replay_matches`, `replay_differs`, `replay_not_replayable`, `replay_no_after_state` | With each `replay_outcome` (rule 4) |
| `changed_outside_agent` | Whose file changed outside the agent's edit tools (rule 4) |

The code is `src/goodall/analysis_layers/document_fidelity/`. Change a rule,
its function, this page and `RULES_VERSION` together.

## What a delegated edit is

A **delegated edit** is a timeline entry of kind `tool_call`, labeled `ai`,
whose tool is `Edit`, `MultiEdit`, `Write` or `NotebookEdit`: the agent changed
a file through one of its file-editing tools. Edits in a subagent's transcript
count too. The timeline keeps these four tools' names, so the edits are read
from the timeline. What the timeline does not keep, the call's `tool_use_id`
and the file's path, is read from the transcript line the entry points at.
Raw records are opened read-only, and the path is used only to compute
`file_key`.

## Rules

Each edit is joined to three things, and then replayed (rule 4).

1. **Its instruction.** The last entry before it in the same transcript, by
   line number, whose actor is `human` and whose kind is `typed_prompt` or
   `queued_prompt`. These are the prompts that reached the agent. A
   `blocked_prompt` never reached it. An `sdk_prompt` has no actor in the
   timeline, because whether the person sent it is undecided, so it is not an
   instruction. Neither is a slash command, an answer to the agent's question
   or a plan approval.
2. **Its result.** The `tool_result` block in the same transcript whose
   `tool_use_id` is the call's `id`. The result's address is the timeline's
   `tool_result` entry for that block. A result that carries the person's
   approval or refusal is listed in the timeline as that action
   (`docs/timeline.md`, rule 4), so the address is then the person's action
   on that line, such as `tool_call_approval_once` or `tool_call_rejection`.
   `result_outcome` comes from the block's `is_error`.
3. **Its before-state.** The latest backup of the file that Claude Code took
   at or before the edit:
   - Claude Code keeps a Claude session's backups in
     `file-history/<session id>/`, which goodall copies to
     `claude-config/<config folder>/file-history/<session id>/` in the log
     directory. Each is named `<file key>@v<version>`. The file key is the
     first 16 hex digits of the SHA-256 of the file's absolute path.
   - After each prompt, Claude Code writes a `file-history-snapshot` line whose
     `messageId` is the prompt's `uuid`. It lists, for every file the agent
     has edited in the Claude session, the latest backup: its file name,
     `version` and `backupTime`. When the file has changed since its last
     backup, a new version is taken as the prompt is sent.
   - Version 1 is taken just before the agent's first edit of the file in the
     Claude session, and no snapshot line names it. So it is the before-state
     whenever no backup named in a snapshot is at or before the edit.
   - A subagent's edit is read against the snapshots of the Claude session
     whose folder holds its transcript.

   So the before-state is exact for an edit that is the file's first in its
   turn. For a later edit of that file in the same turn, the before-state is
   the file as the turn began.
4. **Its replay.** Whether the agent's edit tools alone account for how the
   file changed:
   - **The group.** The edits of one file in one Claude session that share a
     `before_backup_version` are replayed together, in timeline order. That
     is usually one turn's edits of the file. It spans more than one turn
     when the file did not change between them, since no new backup was
     taken.
   - **The replay.** Start from the before-state backup and apply each edit
     to it in memory, using the call's own input from the raw transcript:
     Edit replaces `old_string` with `new_string`, once or, with
     `replace_all`, everywhere; MultiEdit applies its `edits` in order;
     Write replaces the whole file with `content`, so a group that begins
     with a Write needs no before-state. A NotebookEdit is not replayed.
     An edit whose result was an error is skipped: Claude Code's edit tools
     check their input before writing and report a failed check as an error
     without touching the file, and a refused call never ran. An edit with
     no result stops the replay, since whether it ran is unknown.
   - **The next backup.** The earliest backup of the file that a snapshot
     line names with a `backupTime` after the group's last edit. Claude Code
     takes a new backup at a prompt only when the file changed since its
     last one, and a snapshot that names the old backup again keeps that
     backup's older time. So the next backup is the file as it was at the
     first prompt after the edits changed it, and every edit of the file by
     the agent between the before-state and the next backup is in the group.
   - **The comparison.** The replayed text and the next backup are compared
     byte for byte. Where they differ, the file was changed between the two
     backups by something other than the agent's edit tools: the person,
     Bash, or another program. The line counts of the difference come from
     Python's `difflib`.
   - **Notices.** Claude Code writes an `attachment` line of type
     `edited_text_file` when it notices that a file it had read changed
     outside the agent. The timeline lists the line as a plain `entry` with
     `line_type` `attachment`, so the layer reads the attachment's
     `filename` (as a file key) and `timestamp` from the raw line, never its
     `snippet`. A notice counts for a group when it is after the group's
     first edit and before the agent's first edit of the file in its next
     group, in the Claude session's own transcript or a transcript holding
     one of the group's edits.

   Every edit in a group gets the same replay columns, because the backups
   hold the file only at the group's two ends.

These facts about snapshots and backups were worked out on 2026-11-30 from
the development account's own Claude Code 2.1 transcripts and file-history
folders, by reading their structure and never their text. The file-key rule
held for every backup named in 345 transcripts whose file an edit tool had
named. No snapshot line there had `isSnapshotUpdate: true`. If such a line
turns up, its backups are read the same way. The test fixtures hold only
empty snapshots.

## The table `delegated_edits`

One row for each delegated edit, in the timeline's order. Like the timeline,
it holds numbers, values from fixed lists, event addresses and a hash, and
nothing a person or a website wrote (ADR 0019). A file's path counts as such
text, so the file is named by `file_key`.

| column | holds |
|---|---|
| `id` | A number, meaningful only inside this file |
| `kept_in`, `path`, `position`, `content_block`, `kind` | The edit's event address: always `log_directory`, the transcript's path, the line, the content block and `tool_call` |
| `prompt_kept_in`, `prompt_path`, `prompt_position`, `prompt_content_block`, `prompt_kind` | The instruction's event address (rule 1). `prompt_content_block` is always empty, as for every human action. All five are empty when there is no instruction |
| `result_kept_in`, `result_path`, `result_position`, `result_content_block`, `result_kind` | The result's event address (rule 2): `tool_result` with its content block, or the person's action on that line with an empty content block. All five are empty when the timeline has no entry for the result |
| `tool_name` | `Edit`, `MultiEdit`, `Write` or `NotebookEdit` |
| `file_key` | Claude Code's backup hash of the file's path, the part of a backup's name before `@`. Computed from the call's own path, so it is there even when no backup exists. Empty when the call names no path |
| `before_backup_version` | The version of the before-state backup (rule 3), or empty when there is none |
| `instruction_found` | 1 when rule 1 found an instruction, otherwise 0 |
| `before_state_found` | 1 when the backup `before_backup_version` names is in the log directory, otherwise 0 |
| `result_outcome` | `ok`, `error` (the result's `is_error` was true; a refusal is one), or `no_result` (no result in the transcript) |
| `edited_at` | When the agent called the tool, as the timeline writes times |
| `after_backup_version` | The version of the file's next backup (rule 4), or empty when no later snapshot names one |
| `after_state_found` | 1 when the backup `after_backup_version` names is in the log directory, otherwise 0 |
| `replay_outcome` | `matches` (the replay is the next backup, byte for byte), `differs` (it is not), `not_replayable` (the replay could not be carried through; see `replay_failure_reason`) or `no_after_state` (it was, but `after_state_found` is 0) |
| `replay_failure_reason` | Empty unless `replay_outcome` is `not_replayable`. Then one of `no_file_path` (the call names no file), `no_before_state` (the before-state is not in the log directory and the group does not begin with a Write), `not_text` (a backup is not UTF-8), `no_result` (an edit in the group has no result), `unreadable_input` (a call's input is not shaped as its tool takes it), `old_string_not_found`, `old_string_not_unique` (an Edit's old string is missing from the replayed text, or there more than once without `replace_all`) or `notebook_edit` |
| `difference_lines_added`, `difference_lines_removed` | Lines the next backup has that the replay lacks, and the reverse, from `difflib`. Both 0 for `matches`, empty unless the outcome is `matches` or `differs`. A changed line counts once in each |
| `changed_outside_agent` | 1 when the outcome is `differs` or `edited_text_file_notices` is above 0, otherwise 0 |
| `edited_text_file_notices` | How many `edited_text_file` notices of the file count for the group (rule 4) |

The replay columns live on `delegated_edits`, not in a table of their own,
because there is exactly one replay result for each edit. The next step,
which follows whether an edit's text survives and how much is reworked,
reads an edit's before and after versions and its replay outcome together,
and on one table it needs no join.

To read a row beside the timeline, attach both and join on the event address:

```
sqlite3 analyses/document_fidelity/document_fidelity.sqlite3
ATTACH 'timeline/timeline.sqlite3' AS timeline;
SELECT tool_name, result_kind, result_outcome, before_backup_version, after_backup_version, replay_outcome
FROM delegated_edits;
```

## Limits

- **Files changed by Bash.** A file the agent changed through a shell command
  (`sed -i`, a redirect, a script) is not a delegated edit, and Claude Code
  keeps no backup of it. Neither appears here, except when the agent also
  edits that file through its edit tools: then the shell's change shows in
  the replay (rule 4) as a change outside the agent.
- **Files touched by Write with no backup.** A file the agent created has no
  earlier version, so it has no before-state: `before_backup_version` is empty
  and `before_state_found` is 0. Neither does a file Claude Code stopped
  tracking, or one whose backup it pruned before goodall copied it. A backup
  named in a snapshot but missing from the copy keeps its version, with
  `before_state_found` 0. A created file's edits are still replayed when
  the first of them is a Write.
- **Other agents.** Only the Claude family is read. Edits made by Codex,
  Antigravity or another agent, or by the person in an editor, are not here.
  A subagent's edits are here, but its transcript holds no prompt from the
  person, so it has no instruction. Claude Code tracks few of its files in
  the session's backups (about 1 in 65 such edits in the development
  account had one), so most have no before-state either.
- **Work outside work blocks.** Goodall copies an agent session only when it
  has a record inside a work block, and copies the whole session then. An
  edit in a copied session is listed even if it was made outside every work
  block, and an edit in a session with no record in any work block is not
  copied at all. The layer does not say which work block an edit belongs to.
  Compare `edited_at` with `timeline.work_blocks`.
- **The before-state within a turn.** See rule 3: for the second and later
  edits of one file in one turn, the before-state is the file as the turn
  began, not just before that edit.
- **The replay cannot say who changed the file.** `differs` says only that
  something other than the agent's edit tools changed the file between two
  backups. The person in an editor, the agent through Bash, a formatter, a
  build step or another agent all look the same; so do an `edited_text_file`
  notice's causes. Comparing `timeline.entries` in the window (a Bash call,
  the person's ActivityWatch events) can narrow it down, but this layer does
  not.
- **The replay cannot say when within the window.** A change outside the
  agent is placed only between the before-state and the next backup, which
  may be several turns apart when the agent's edits made no net change
  (all of them failed, say). A notice made after the next prompt but before
  the agent's next edit of the file is counted for the earlier group.
- **Exact matching only.** Claude Code may accept an old string that
  differs from the file only in its quotation marks, and keeps a file's line
  endings when writing. The replay does neither, so such an edit shows as
  `old_string_not_found`, or as a difference in every line. A `differs` on
  a file with Windows line endings deserves a second look.
- **Failed edits are taken to change nothing.** If an edit tool ever wrote
  part of a file and then reported an error, the replay would skip it and
  show the difference as a change outside the agent.
- **Not replayable is not innocent.** `not_replayable` says nothing about
  changes outside the agent, apart from any notices. An
  `old_string_not_found` after a successful edit often means the file had
  already changed outside the agent, but it is not counted as such.
- **Notebooks and binary files.** NotebookEdit is not replayed, and a backup
  that is not UTF-8 text is `not_text`.
- **Instructions are the last prompt, not the reason.** The prompt before an
  edit may not be the one that asked for it, such as when a queued prompt
  arrives mid-turn. The layer records order, not intent.
- **`file_key` is a hash of a path.** Someone who guesses a path can check the
  guess against it, so a release treats it like the event addresses' paths.
- **Undocumented Claude Code behavior.** The file-key rule and the
  snapshot semantics come from Claude Code 2.1's files, not from its
  documentation. A later version could change either. If it changes the hash,
  `before_state_found` falls to 0 for every edit, which the `--json` counts
  show. The `edited_text_file` attachment is undocumented too; if it is
  renamed, `edited_text_file_notices` falls to 0 and only the comparison
  remains.

## Not confirmed

Checked against synthetic records, and the snapshot rules against the
development account's own files. The replay (rule 4) was built from those
snapshot rules and from Claude Code's descriptions of its own edit tools,
and checked only against synthetic records: how often real edits replay
exactly, and how Claude Code times an `edited_text_file` notice against the
next backup, are not yet known. Not yet run on a real eval's log directory.

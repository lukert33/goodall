# The `document_fidelity` layer: rules version 1

`document_fidelity` is goodall's first analysis layer (ADR 0026,
`docs/analysis-layers.md`). It adapts DELEGATE-52 (`docs/related-work.md`,
"DELEGATE-52: LLMs corrupt documents when you delegate") to real work.
DELEGATE-52 has a model edit a document and scores how much of the original
comes back. Real work has no original to score against, so this layer follows
what became of each edit an agent made to a file. Version 1 finds the edits
and joins each to the person's instruction before it, the tool's result, and
the copy of the file Claude Code kept before it. Comparing those copies with
what came after is for later rules.

It is **factual**: two analysts with different theories of good oversight would
both accept that an edit happened, which prompt came before it and which
backup holds the file before it. Every run deletes and rebuilds it.

```
goodall analyze document_fidelity
goodall analyze document_fidelity --json
```

The database is `analyses/document_fidelity/document_fidelity.sqlite3` in the
log directory. `--json` reports three counts: `delegated_edits`,
`with_instruction` (edits with an instruction found) and `with_before_state`
(edits whose before-state is in the log directory).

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

Each edit is joined to three things.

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

To read a row beside the timeline, attach both and join on the event address:

```
sqlite3 analyses/document_fidelity/document_fidelity.sqlite3
ATTACH 'timeline/timeline.sqlite3' AS timeline;
SELECT tool_name, result_kind, result_outcome, before_backup_version FROM delegated_edits;
```

## Limits

- **Files changed by Bash.** A file the agent changed through a shell command
  (`sed -i`, a redirect, a script) is not a delegated edit, and Claude Code
  keeps no backup of it. Neither appears here.
- **Files touched by Write with no backup.** A file the agent created has no
  earlier version, so it has no before-state: `before_backup_version` is empty
  and `before_state_found` is 0. Neither does a file Claude Code stopped
  tracking, or one whose backup it pruned before goodall copied it. A backup
  named in a snapshot but missing from the copy keeps its version, with
  `before_state_found` 0.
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
- **Instructions are the last prompt, not the reason.** The prompt before an
  edit may not be the one that asked for it, such as when a queued prompt
  arrives mid-turn. The layer records order, not intent.
- **`file_key` is a hash of a path.** Someone who guesses a path can check the
  guess against it, so a release treats it like the event addresses' paths.
- **Undocumented Claude Code behavior.** The file-key rule and the
  snapshot semantics come from Claude Code 2.1's files, not from its
  documentation. A later version could change either. If it changes the hash,
  `before_state_found` falls to 0 for every edit, which the `--json` counts
  show.

## Not confirmed

Checked against synthetic records, and the snapshot rules against the
development account's own files. Not yet run on a real eval's log directory.

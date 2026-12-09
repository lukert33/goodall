# The `document_fidelity` layer: rules version 5

`document_fidelity` is goodall's first analysis layer (ADR 0026,
`docs/analysis/analysis-layers.md`). It adapts DELEGATE-52 (`docs/research/related-work.md`,
"DELEGATE-52: LLMs corrupt documents when you delegate") to real work.
DELEGATE-52 has a model edit a document and scores how much of the original
comes back. Real work has no original to score against, so this layer follows
what became of each edit an agent made to a file. It finds the edits and
joins each to the person's instruction before it, the tool's result, and the
copy of the file Claude Code kept before it. Version 2 adds the replay
check: it applies each file's edits to that copy and compares the result
with the copy Claude Code kept next, which shows when something other than
the agent's edit tools changed the file. Version 3 adds the outcome: it
follows the lines each edit wrote and removed into the file's later copies,
and reports how many survive, how many were reworked and how many removed
lines came back (rule 5). Version 4 adds the sufficiency report: which
edits have everything an outcome needs (`analyzable`), and how much of the
agent's other delegation, such as web research, shell commands and
subagents, the layer counts but does not tie to an outcome. It also
describes each edit's before-state by DELEGATE-52's five characteristics,
and the edited file by its category (rule 6). Version 5 takes a relayed or
wrapped prompt as an edit's instruction, as it does a typed one (rule 1).

It is **factual**: two analysts with different theories of good oversight would
both accept that an edit happened, which prompt came before it, which backup
holds the file before it, whether the edits alone turn one backup into the
next, and which of an edit's lines a later backup still holds. It says
**rework**, never "mistake" (`GLOSSARY.md`, ADR 0018): that a line changed
later is a fact; whether the change fixed something is a judgment. Every run
deletes and rebuilds it.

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
| `with_later_versions` | With at least one later version (rule 5) |
| `lines_basis_replay`, `lines_basis_replay_and_after_backup`, `lines_basis_backups_and_edit_input`, `lines_basis_not_measured` | With each `lines_basis` (rule 5) |
| `large_rework` | Whose rework is large (rule 5) |
| `changed_later_by_outside_agent`, `changed_later_by_agent_after_human_prompt`, `changed_later_by_agent_unprompted`, `changed_later_by_unknown` | With each `changed_later_by` (rule 5) |

And these, each a number of lines, summed over the edits that were measured
and have at least one later version, so that any two can be divided:

| count | lines |
|---|---|
| `lines_written`, `lines_surviving`, `lines_reworked` | The edits wrote; of those, still unchanged in the latest version; of those, changed or removed by a later version |
| `lines_removed`, `lines_restored` | The edits removed; of those, put back by a later version |
| `lines_reworked_in_large_rework` | Reworked lines that came from large-rework edits. Divided by `lines_reworked`, it is the share of all rework that came in large drops, the question DELEGATE-52 asks |

The share is left to the reader to divide because every count is a whole
number, so the shape of `--json` stays the same when there is no rework.

After these come the sufficiency counts, defined in "Sufficiency report"
below. Every count is always present, 0 when there is nothing to count.
Without `--json`, `goodall analyze document_fidelity` shows the counts and
then the headline built from them.

The code is `src/goodall/analysis/analysis_layers/document_fidelity/`. Change a rule,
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

Each edit is joined to three things, then replayed (rule 4), then followed
into the file's later versions (rule 5), and its document is described
(rule 6).

1. **Its instruction.** The last entry before it in the same transcript, by
   line number, whose actor is `human` and whose kind is `typed_prompt`,
   `queued_prompt`, `relayed_prompt` or `wrapped_prompt`
   (`docs/attribution/human-action-rules.md`). These are the prompts that
   reached the agent from the person, whether typed, passed on or composed
   around what they sent by an app. A
   `blocked_prompt` never reached it. An `sdk_prompt` has no actor in the
   timeline, because whether the person sent it is undecided, so it is not an
   instruction. Neither is a slash command, an answer to the agent's question
   or a plan approval.
2. **Its result.** The `tool_result` block in the same transcript whose
   `tool_use_id` is the call's `id`. The result's address is the timeline's
   `tool_result` entry for that block. A result that carries the person's
   approval or refusal is listed in the timeline as that action
   (`docs/attribution/timeline.md`, rule 4), so the address is then the person's action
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
5. **Its outcome.** What became of the lines the edit wrote and removed in
   the file's **later versions**: the backups of the file that the Claude
   session's snapshot lines name with a version above the edit's
   `after_backup_version`, oldest first. One not in the copy, or not UTF-8,
   is passed over, and the next one read covers both changes.
   - **Comparing lines.** Versions are split into lines and compared with
     Python's `difflib`, with each line's trailing whitespace and line
     ending removed first. So an editor that strips trailing spaces, or a
     file moved between Windows and Unix line endings, has not reworked
     anything. Blank lines are never counted as written, removed, reworked
     or restored, since they carry no content; they still take part in the
     diff that lines the versions up. A line is followed by position,
     through the lines `difflib` finds unchanged from one version to the
     next.
   - **A line the agent wrote** depends on the replay, and `lines_basis`
     says which way was used:
     - `replay`: the replay `matches`. The group's edits are replayed one
       more at a time, so the text after each edit is known. An edit wrote
       the lines its own step inserted that reach the after-state
       unchanged. A line a later edit in the same group rewrote is that
       later edit's. An edit removed the lines its own step took out.
     - `replay_and_after_backup`: the replay `differs`. As for `replay`,
       but an edit's line counts only if the after backup still holds it
       unchanged where the replay put it. A line something else changed
       before the backup was taken never reached a backup as the agent
       wrote it, and is not counted.
     - `backups_and_edit_input`: the replay could not be carried through
       (`not_replayable`), but both the before-state and the after backup
       are text. An edit wrote the lines the after backup inserted
       relative to the before-state whose text is a line of what its input
       writes (`new_string`, MultiEdit's `new_string`s, or Write's
       `content`); it removed the lines the after backup dropped whose
       text is a line of what its input replaces. Each line of the input
       accounts for at most one line. An edit whose tool reported an error
       wrote nothing.
     - `not_measured`: there is no after backup to read (`no_after_state`,
       or a backup that is missing or not text), or no replay and no
       before-state, or the edit is a NotebookEdit, has no result, or has
       an input of the wrong shape. Its line columns are empty.
   - **survival** (what DELEGATE-52 calls the score): of the lines the edit
     wrote, the share still present, unchanged, in the latest later
     version, comparing the after-state with that version directly.
   - **rework** (the analog of DELEGATE-52's corruption): of the lines the
     edit wrote, the share a later version changed or removed, following
     the lines version by version. A line changed and later changed back
     is both reworked and surviving, so `survival` and `rework` need not
     add up to 1.
   - **restoration** (the analog of DELEGATE-52's deletion): of the lines
     the edit removed, the share a later version put back: a later version
     inserted a line with the same text. This is the one rule that matches
     by text rather than by position, since a removed line has no position
     to follow. Each inserted line puts back at most one removed line.
   - **large rework**: `rework` above `LARGE_REWORK_THRESHOLD`, 0.10 (in
     `outcomes.py`). DELEGATE-52 found 80–98% of its loss in rare drops of
     10 or more (it says "10%" in one place and "10 points" in another).
     The count `lines_reworked_in_large_rework` over `lines_reworked`
     asks the same of real work.
   - **Who made the later change** (`changed_later_by`). For each later
     version, the groups of the file's edits whose before-state is at or
     after the version before it and below this one made it:
     - each of their edits that ran (result `ok`) adds
       `agent_after_human_prompt` when it has an instruction (rule 1), and
       `agent_unprompted` when not;
     - a group with `changed_outside_agent` (rule 4) adds `outside_agent`;
     - an edit with no result adds `unknown`, since whether it ran is
       unknown;
     - a later version with no group at all adds `outside_agent`. Claude
       Code takes a new backup only when the file changed, and none of the
       agent's edit tools touched it in between, which is what a replay of
       no edits would show.

     When several made one version, the first in this precedence is kept:
     `outside_agent`, `agent_after_human_prompt`, `agent_unprompted`,
     `unknown`. A change outside the agent comes first because the agent's
     own edits already show in rule 4, and the change they do not explain
     is the one only this layer can point at; a prompted edit comes before
     an unprompted one because it follows something the person said. The
     edit's value is the one of the first later version that reworked or
     restored any of its lines: where the rework began. One column, and one
     precedence, keeps it to a single `GROUP BY`. Counts per value would
     need four columns and would still have to split a version's reworked
     lines among its makers, which the backups cannot do.
   - **No later version.** `later_versions_observed` is 0, and every column
     from `lines_surviving` to `changed_later_by` is empty. An edit nobody
     has looked at since is not an edit that survived, so the row does not
     report full survival. `lines_written` and `lines_removed` are still
     given when they could be found.
6. **Its document.** DELEGATE-52 (Appendix G.1) relates how much of a
   document survives to five characteristics of the document. The layer
   computes the same five on the edit's before-state, by
   `characteristics.py`, so real outcomes can be read against them:
   - `before_naturalness`: the share of words that are function words
     (from a short fixed English list), over 0.45, so typical prose is
     near 1 and code or data near 0;
   - `before_numeric_fraction`: the share of whitespace-separated tokens
     holding a digit;
   - `before_vocabulary_richness`: distinct words over all words, with no
     correction for length, so it falls as a document grows;
   - `before_repetitiveness`: the share of word 5-gram positions whose
     5-gram occurs more than once;
   - `before_structural_density`: the share of characters that are neither
     letters nor whitespace.

   Words are runs of letters and digits, lowercased. The edits of one group
   share a before-state, so they share its characteristics. An edit with
   no before-state in the copy, or one that is not UTF-8, has none: the
   five columns are empty.

   `file_category` is the category of the edited file, from its name's
   extension, by a fixed table that maps extensions to DELEGATE-52's five
   domains (`science_and_engineering`, `code_and_configuration`,
   `creative_and_media`, `structured_records`, `everyday`), or `unknown`.
   The name is read from the call's own path, the one read for `file_key`,
   and only the category is kept. It is given for every edit whose call
   names a file, with or without a before-state, and is empty only when
   the call names none.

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
| `lines_basis` | How the edit's lines were found (rule 5): `replay`, `replay_and_after_backup`, `backups_and_edit_input` or `not_measured` |
| `lines_written` | Non-blank lines the edit wrote that reached its after-state unchanged. Empty when `lines_basis` is `not_measured` |
| `lines_removed` | Non-blank lines the edit removed. Empty when `lines_basis` is `not_measured` |
| `later_versions_observed` | How many later versions of the file were read (rule 5). 0 means nothing can be said, and every column below is empty |
| `lines_surviving` | Of `lines_written`, how many are unchanged in the latest later version |
| `lines_reworked` | Of `lines_written`, how many a later version changed or removed |
| `lines_restored` | Of `lines_removed`, how many a later version put back |
| `survival` | `lines_surviving` over `lines_written`, from 0 to 1; empty when `lines_written` is 0 |
| `rework` | `lines_reworked` over `lines_written`; empty when `lines_written` is 0 |
| `restoration` | `lines_restored` over `lines_removed`; empty when `lines_removed` is 0 |
| `large_rework` | 1 when `rework` is above `LARGE_REWORK_THRESHOLD` (0.10), 0 when not, empty when `rework` is |
| `changed_later_by` | Who made the first later version that reworked or restored any of the edit's lines: `outside_agent`, `agent_after_human_prompt`, `agent_unprompted` or `unknown`. Empty when no later version did |
| `later_state_observed` | 1 when `later_versions_observed` is above 0, otherwise 0 |
| `analyzable` | 1 when the edit has every ingredient an outcome needs (see "Sufficiency report"), otherwise 0 |
| `file_category` | The edited file's category (rule 6): `science_and_engineering`, `code_and_configuration`, `creative_and_media`, `structured_records`, `everyday` or `unknown`. Empty when the call names no file |
| `before_naturalness`, `before_numeric_fraction`, `before_vocabulary_richness`, `before_repetitiveness`, `before_structural_density` | The before-state's five characteristics (rule 6), each a number from 0 (naturalness can exceed 1). Empty when the before-state is not in the copy or is not text |

The replay and outcome columns live on `delegated_edits`, not in tables of
their own, because there is exactly one replay result and one outcome for
each edit, and an analysis reads an edit's outcome beside its instruction,
its replay and its basis. On one table it needs no join, and a row with
`later_versions_observed` 0 sits next to the reason in `after_state_found`
and `replay_outcome`.

To read a row beside the timeline, attach both and join on the event address:

```
sqlite3 analyses/document_fidelity/document_fidelity.sqlite3
ATTACH 'timeline/timeline.sqlite3' AS timeline;
SELECT tool_name, result_kind, result_outcome, before_backup_version, after_backup_version, replay_outcome
FROM delegated_edits;
```

How much of the eval's rework came from large drops, and who made the later
changes:

```
SELECT SUM(lines_reworked * large_rework) * 1.0 / SUM(lines_reworked) FROM delegated_edits;
SELECT changed_later_by, COUNT(*), SUM(lines_reworked) FROM delegated_edits
WHERE changed_later_by IS NOT NULL GROUP BY changed_later_by;
```

## Sufficiency report

The BlueDot question this layer serves is whether the record is enough to
find delegation and tie it to an outcome. Survival and rework describe only
the edits they could be measured on, so the layer also says how many those
are, and how much of the agent's delegation is something else. The table
`sufficiency` holds one row per measure, `name` and `value`, whole numbers
only (ADR 0019). It holds every count `--json` gives, the ones above
included, under the same names.

### Analyzable

An edit is **analyzable** when all five hold:

1. an instruction was found (`instruction_found` is 1, rule 1);
2. its before-state is in the log directory (`before_state_found` is 1,
   rule 3);
3. its after-state is in the log directory (`after_state_found` is 1,
   rule 4);
4. its lines were found (`lines_basis` is not `not_measured`, rule 5);
5. at least one later version was read (`later_state_observed` is 1,
   `later_versions_observed` above 0, rule 5).

These are the ingredients of the outcome: who asked, what the file was,
what the edit made of it, and what became of that. An edit lacking one is
still listed and counted, but its survival, rework and restoration do not
reach the headline. A file the agent created has no before-state, so its
edits are never analyzable, even when its lines were followed from a
Write.

### The counts

What the delegated edits lack, each a number of edits:

| count | edits |
|---|---|
| `edits_lacking_instruction` | `instruction_found` 0 |
| `edits_lacking_before_state` | `before_state_found` 0 |
| `edits_lacking_after_state` | `after_state_found` 0 |
| `edits_lacking_measured_lines` | `lines_basis` `not_measured` |
| `edits_lacking_later_state` | `later_state_observed` 0 |
| `analyzable_edits` | `analyzable` 1 |

Lines summed over the analyzable edits only, so that the headline's shares
are shares of analyzable edits:

| count | lines |
|---|---|
| `analyzable_lines_written`, `analyzable_lines_surviving`, `analyzable_lines_reworked` | As `lines_written`, `lines_surviving` and `lines_reworked` |
| `analyzable_lines_removed`, `analyzable_lines_restored` | As `lines_removed` and `lines_restored` |

Delegation events beyond edits. A **delegation event** here is an agent
tool call: a timeline entry of kind `tool_call` whose actor is `ai`, in a
Claude session's transcript or a subagent's. Each falls in one **tool
group**, from a fixed list, by the timeline's `tool`:

| group | tools |
|---|---|
| `file_edit` | `Edit`, `MultiEdit`, `Write`, `NotebookEdit` |
| `file_read` | `Read`, `Glob`, `Grep`, `LS`, `NotebookRead` |
| `shell` | `Bash`, `BashOutput`, `KillShell` |
| `web_research` | `WebSearch`, `WebFetch` |
| `subagent` | `Agent`, `Task` (its older name), `SendMessage` |
| `other` | Every other tool, `mcp_tool` and `other_tool` included |

| count | holds |
|---|---|
| `ai_tool_calls` | Every agent tool call |
| `ai_tool_calls_<group>` | Those in each group |
| `tool_group_tied_to_an_outcome_<group>` | 1 for a group this layer ties to an outcome, 0 for one it does not. Today only `file_edit` is 1 |
| `ai_tool_calls_tied_to_an_outcome`, `ai_tool_calls_not_tied_to_an_outcome` | Agent tool calls in groups that are tied, and that are not |
| `ai_tool_calls_in_subagents` | Agent tool calls in a subagent's transcript (`in_subagent` 1). They are in the counts above too, as is the call that started the subagent |

What the layer cannot see, or sees only in part:

| count | holds |
|---|---|
| `bash_calls` | Agent calls to `Bash`. Any file one changed is not a delegated edit and has no backup of its own (see "Limits") |
| `changed_outside_agent`, `changed_later_by_outside_agent` | Edits whose file changed outside the agent's edit tools before the after backup (rule 4), and edits whose first rework came from outside the agent (rule 5). Defined above |
| `edits_with_edited_text_file_notices` | Edits with at least one `edited_text_file` notice (rule 4). A count of edits, not of notices, since one notice counts for every edit in its group |
| `timeline_entries_from_claude`, `timeline_entries_from_activitywatch`, `timeline_entries_from_record_repo` | Timeline entries from each source. Work in other applications shows only as ActivityWatch entries, and none is tied to an edit |
| `ai_tool_calls_outside_work_blocks` | Agent tool calls no part of which was inside a work block, by the overlap rule `goodall timeline` uses (`docs/attribution/timeline.md`) |
| `delegated_edits_outside_work_blocks` | Delegated edits made outside every work block, by the same rule |
| `work_blocks` | Ended work blocks in the timeline |

### The headline

`goodall analyze document_fidelity` ends with a headline, built from the
counts each time it is shown and never stored. For a work block with some
research, a shell command, a subagent, a read and one edit:

```
1 delegated edit; 100% analyzable; of those, 50% of agent-written lines
survived, 50% were reworked, 50% of removed lines were restored.

6 other delegation events (3 web research, 1 shell, 1 subagent, 1 file read)
are not tied to an outcome by this layer.

Not seen: what 1 Bash call changed in files. Seen only as a later backup: 1
edit was changed later outside the agent. 1 agent tool call was outside every
work block.

document_fidelity rules version 5. Main limits: ...
```

- The share analyzable is `analyzable_edits` over `delegated_edits`. The
  three line shares are `analyzable_lines_surviving` and
  `analyzable_lines_reworked` over `analyzable_lines_written`, and
  `analyzable_lines_restored` over `analyzable_lines_removed`.
- A share is a whole percent. One above 0 that would round to 0 is "under
  1%", and one below the whole that would round to 100 is "over 99%".
- A share whose denominator is 0 is **not measurable**, never 0%. With no
  delegated edits at all, the first sentence says so, and the rest of the
  headline still reports the other delegation events.
- The other delegation events are `ai_tool_calls_not_tied_to_an_outcome`,
  with each group that has any.

`--json` gives the counts and not the headline, so a program divides them
itself.

### What the report cannot count

These would need something the timeline does not hold, so they are left
out rather than read from raw records:

- **Time in other applications by category.** The timeline names an
  application from a fixed list, but has no fixed list of application
  categories (browser, editor, terminal), so ActivityWatch time cannot be
  split by category. The report counts entries per source instead.
- **What a Bash call changed.** The timeline keeps the tool, not the
  command, so a Bash call that wrote a file cannot be told from one that
  listed a folder.
- **What research led to.** A web search or a page fetched has no outcome
  the timeline can follow: whether its result was used, in a file, in a
  later prompt or in a purchase made in a browser, is not recorded.
- **What a subagent did.** Its own tool calls are counted, under their own
  groups, but the subagent's work is not tied to the call that started it.
- **Delegation that is not a tool call.** An answer the agent gave in words,
  which the person then acted on, is not counted as a delegation event.
- **Survival, rework and restoration by file category.** Left out to keep
  the counts small: it would add five line totals for each of six
  categories. A follow-up. Until then, the column `file_category` gives it
  in one query:

  ```
  SELECT file_category, COUNT(*), SUM(lines_written), SUM(lines_surviving),
         SUM(lines_reworked), SUM(lines_removed), SUM(lines_restored)
  FROM delegated_edits WHERE analyzable = 1 GROUP BY file_category;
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
  copied at all. The layer does not say which work block an edit belongs to,
  only how many are outside every one (`delegated_edits_outside_work_blocks`).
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
- **A later version is a snapshot, not a history.** A backup shows the file
  only as it was when Claude Code took it, at a prompt. Changes made and
  undone between two backups are invisible, several changes between two
  backups look like one, and the order of changes within that window is
  unknown. So rework counts what a backup shows changed, not every change,
  and `changed_later_by` names who made a version, not who touched a given
  line, when several did.
- **Changes after the last backup are invisible.** Claude Code takes a
  backup only at a prompt in the same Claude session, and only of files the
  agent has edited there. Whatever happened to the file after the session's
  last prompt, in an editor, in another Claude session or in another
  program, is not seen. An edit's survival is survival up to the last
  backup goodall has of the file, never in the finished work. An edit near
  the end of a Claude session often has no later version at all, and then
  nothing is said of it.
- **One Claude session's backups only.** Later versions come from the edit's
  own Claude session. Another session that edits the same file keeps its
  own backups, which are not read here; its change shows only as a new
  version in this session, made `outside_agent`.
- **Edits within one turn are not rework.** Lines one edit wrote and a
  later edit in the same group rewrote before any backup was taken are
  counted as the later edit's, not as rework of the earlier one. So are
  lines the person changed before the after backup, under
  `replay_and_after_backup`: they never reached a backup as the agent wrote
  them.
- **Restoration matches by text.** A removed line counts as put back when a
  later version inserts a line with the same text anywhere in the file, so
  a common line (a closing brace, a repeated heading) can look restored.
- **`backups_and_edit_input` is a weaker basis.** It counts a changed line
  as the edit's when the edit's own input holds the same text, so a line
  that something else wrote with that text is taken as the agent's, and a
  line the agent wrote that something else then changed before the backup
  is missed.
- **The characteristics are DELEGATE-52's in spirit, not in number.** The
  paper does not publish its function-word list or its tokenizer, so
  `before_naturalness` and the word-based measures will not match its
  scores, and the function words are English only. `file_category` goes
  by extension, so a file with none, such as a `Makefile`, is `unknown`.
  The characteristics describe the file before the edit's turn began
  (rule 3), not just before the edit.
- **Rework is not a mistake.** A reworked line was changed later; it may
  have been wrong, or the person's plans may have changed, or the agent may
  have refined its own work. Telling those apart is a judgment (ADR 0018).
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
next backup, are not yet known. The outcome (rule 5) was checked only
against synthetic records too: how many real edits have a later version,
and how often `backups_and_edit_input` is needed, are not yet known. Not
yet run on a real eval's log directory.

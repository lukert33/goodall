# Human-action rules, version 6

These are the rules `goodall.attribution.human_actions` uses to find what the person did in
one Claude Code transcript. Each rule is a function in
`src/goodall/attribution/human_actions.py`, named below; every fixed string a rule matches
is in `claude_code_markers()`. Change a rule, its function and this page in the
same commit, and raise `RULES_VERSION` (ADR 0004).

Observed against Claude Code 2.1.x transcripts in November 2026. Claude Code's
transcript format is internal, so any of these strings may change in a new
version.

## What comes back

`parse_human_actions(path)` returns `actions`, in transcript order,
`unfamiliar_entries`, and `counted_entries_by_line`: the `sessionId` and
`uuid` of every entry the file counts, by line number, which is every entry
with both except a copy (rule 0). Readers of several transcripts use it for
rule 0b. Every action has these common fields:

- `source`: always `claude_code_transcript`.
- `kind`: one of the kinds below.
- `rule`: the name of the rule function that found it.
- `line_number`, `entry_id` (the entry's `uuid`), `session_id` (the entry's
  `sessionId`) and `transcript_path`: where it was found.
- `timestamp`: the entry's timestamp, as written.
- `duration_seconds`: always empty; a transcript entry is a moment.

An action that a rule reads from one tool result block also has
`content_block`: that block's place in the entry's `message.content` list,
counting from 0 as Claude Code numbered it, every item counted. It tells
apart two actions of one kind on one line, such as two refused calls, so each
has an event address of its own in the timeline (ADR 0026). These rules set
it, all in the next section: `rejection_from_tool_result`,
`interruption_from_tool_result`, `question_answer_from_tool_result` and
`plan_approval_from_tool_result`. An action read from the entry as a whole has
it empty: the three permission decision rules (the decision is written on the
entry, not on a block), and every rule for a prompt, a marker, a shell or
slash command, a queued or blocked prompt, and a permission mode change.

`source`, `kind` and `rule` are there so kinds can be merged or renamed after
looking at real results, without re-reading transcripts.

| kind | rule | extra fields |
|---|---|---|
| `typed_prompt` | `is_typed_prompt` | `text`, `image_count` |
| `relayed_prompt` | `is_relayed_prompt` | `text`, `image_count`, `wrapper` (the known prompt wrapper it opens with, or empty) |
| `wrapped_prompt` | `is_wrapped_prompt` | `text`, `image_count`, `wrapper` |
| `interruption` | `interruption_from_marker`, `interruption_from_tool_result` | `interrupted` (`"generate"` or `"tool_call"`), `interrupted_tool_call_id` |
| `tool_call_rejection` | `rejection_from_tool_result`, `rejection_from_permission_decision` | `tool_call_id`, `tool_name`, `decision` (always `"reject"`), `feedback` |
| `shell_command` | `shell_command_from_bash_input` | `text` (the command as typed), `output_line_number`, `output_entry_id` |
| `slash_command` | `slash_command_from_command_tags` | `command_name`, `arguments` (both as typed), `command_type` (`"local"` or `"prompt"`) |
| `tool_call_approval_once` | `approval_from_permission_decision` | `tool_call_id`, `tool_name`, `decision` (always `"approve"`), `permission_source`, `grant_scope`, `rule_source` |
| `tool_call_approval_always` | `approval_from_permission_decision` | as above |
| `permission_prompt_dismissal` | `dismissal_from_permission_decision` | `tool_call_id`, `tool_name`, `decision` (always `"reject"`) |
| `question_answer` | `question_answer_from_tool_result` | `tool_call_id`, `question_count`, `answers` (as given) |
| `plan_approval` | `plan_approval_from_tool_result` | `tool_call_id`, `decision` (always `"approve"`) |
| `queued_prompt` | `queued_prompt_from_attachment` | `text`, `image_count` |
| `sdk_prompt` | `is_sdk_prompt` | `text`, `image_count` |
| `permission_mode_change` | `permission_mode_change_between_prompts` | `from_mode`, `to_mode` |
| `blocked_prompt` | `blocked_prompt_from_hook_warning` | `text` (the queued prompt, if found) |

`tool_name` is read from the assistant entry that made the call, when it is in
the same transcript; only the name is kept, never the tool's input.

`interrupted` and `decision` use the values of Inspect's InterruptEvent and
ApprovalEvent.

## Rules

Human actions are found in entries of type `user`, and in two other places
described at the end of this list (a queued prompt in an `attachment` entry,
a blocked prompt in a `system` entry). The action's `rule` is the name of the
function that applied it.

### Before any rule: each entry is counted once

0. **A copy from another session** (`is_copied_from_another_session`). New
   in version 5. A forked or side session's transcript begins with copies of
   its parent's entries, `uuid` and all, each still naming the parent's
   `sessionId`. An entry naming a session other than its transcript's own
   gives no action: it is counted in the transcript of the session that
   wrote it. A transcript's own session (`own_session_of`) is the one its
   file is named for (`<session id>.jsonl`), or, for a subagent's
   transcript, the folder above `subagents/`. When no entry in the file
   names that session (a renamed or hand-made file), nothing is taken for a
   copy. Tool calls and queued prompts are still remembered from a copy,
   since the session's own entries may answer them. On one Mac's
   transcripts in December 2026 this removed about 40% of typed prompts.

0b. **An entry kept in another transcript too**
   (`is_counted_in_another_transcript`). New in version 6. Claude Code
   sometimes keeps one session's transcript under two project folders,
   `<folder A>/<session id>.jsonl` and `<folder B>/<session id>.jsonl`,
   probably when the session's working folder moves. Both files are named
   for the session, so rule 0 takes neither for a copy. Where goodall reads
   several transcripts at once (`human_actions_in_time_range` in
   `goodall.attribution.human_activity`, the timeline, and the backfill's
   preview timeline), an entry whose `sessionId` and `uuid` are
   counted in more than one of them is counted once: in the transcript first
   by path, compared folder by folder (`first_transcript_of_each_entry`),
   whatever order the files were given in. The choice goes entry by entry,
   so a copy that holds only part of the session gives the entries the
   other file lacks. An entry with no `sessionId` or no `uuid` is never
   matched with another. One file's own parse cannot see the other file and
   still counts every entry it holds. On one Mac's transcripts in December
   2026, about 8,800 `uuid`s matched their own session in more than one
   file, about 220 of them the person's prompts (counts only).

### In a `user` entry carrying a tool result

1. **Rejection** (`rejection_from_tool_result`). A tool result with
   `is_error: true` whose text begins "The user doesn't want to proceed with
   this tool use". Feedback is the text after "the user said:", if present.
   `toolDenialKind` is not used: it reads `permission-rule` both for a
   configured rule and for a refusal with feedback. Declining the agent's
   question tool and rejecting its plan are rejections, named by `tool_name`.
2. **Interruption of a running tool** (`interruption_from_tool_result`). A tool
   result with `is_error: true` whose text begins "The user doesn't want to take
   this action right now". The result's `tool_use_id` names the interrupted
   call.
3. **Question answer** (`question_answer_from_tool_result`). A tool result
   that is not an error, on an entry whose `toolUseResult` has a `questions`
   list and an `answers` object: the person answered the agent's question
   tool (AskUserQuestion). `answers` are the answer values; the questions are
   the model's words and are not kept.
4. **Plan approval** (`plan_approval_from_tool_result`). A tool result that
   is not an error, whose text begins "User has approved your plan", answering
   a call to `ExitPlanMode` (or a call not in this transcript, when the text
   alone decides).
5. **Permission decision** (`approval_from_permission_decision`,
   `dismissal_from_permission_decision`, `rejection_from_permission_decision`,
   applied together by `permission_decision_from_entry`). Claude Code 2.1.289 and later write
   `permissionDecision` (`decision`, `source`, and sometimes `reasonType`,
   `grantScope`, `ruleSource`) on every tool result entry. It is read only
   when the entry answers exactly one call (every entry in the structure scan
   did), and only when rules 1 to 4 found nothing in the entry: answering the
   question tool also writes a `user_temporary` approval, which is part of
   the answer.
   - `source: user_temporary`, `decision: accept`: `tool_call_approval_once`.
   - `source: user_permanent`, `decision: accept`: `tool_call_approval_always`,
     the person chose "always allow" and a standing rule was added
     (`ruleSource` says where, such as `localSettings`).
   - `source: user_abort`, `decision: reject`: `permission_prompt_dismissal`,
     the person dismissed the prompt without choosing. Seen once in the scan;
     what the person did to dismiss it is not recorded.
   - `source: user_reject`, `decision: reject`: `tool_call_rejection`, the
     person refused the call. Seen in Claude Code 2.1.326 on a refusal with
     feedback, where rule 1 had already found it, so it is not counted again.
     When rule 1 does not recognize the text, this rule finds the rejection
     instead, with no feedback.
   - `source: config` (a settings rule, the permission mode or the auto-mode
     classifier) and `source: hook` decided without the person: no action.
   - Any other source is reported as unfamiliar.

   A refusal the person chose carried no `permissionDecision` in the
   structure scan, and `user_reject` in the 2026-11-17 hand test; rule 1
   finds it either way. Approvals in transcripts older than 2.1.289 are not
   recorded.

### In a `user` entry with text

6. **Interruption marker** (`interruption_from_marker`). An entry whose whole
   text is "[Request interrupted by user]" (`generate`) or "[Request
   interrupted by user for tool use]" (`tool_call`, call id unknown). When the
   entry's parent is a rejection, the marker is the end of that rejection and
   is not counted again.
7. **Prepended context** (`strip_prepended_context`). Leading
   `<system-reminder>...</system-reminder>` blocks are removed; what is left is
   what the person typed. Rules 9 to 12 read what is left.
8. **From the person** (`is_from_the_person`). Shared by rules 9 to 11: an
   entry is ruled out when it has `isMeta`, `isCompactSummary` or
   `isSidechain` true, or its `origin.kind` is present and not `human`, or it
   has no `origin` and a `turnOrigin` other than `human` (seen: `sdk`,
   `peer`, `task_notification`, `host_synthetic`, `scheduled`).
   `promptSource` is not used: an app that drives Claude Code through the SDK
   writes `promptSource: sdk` on prompts the person typed.
9. **Shell command** (`shell_command_from_bash_input`). Text that begins with
   `<bash-input>`: the person ran `!command`. `text` is what is inside the
   tags. If `<bash-stdout>` or `<bash-stderr>` follows in the same entry
   (newer Claude Code), the output link is that entry. In older Claude Code
   the output is the next entry, beginning with `<bash-stdout>` or
   `<bash-stderr>`, whose `parentUuid` is the command's entry;
   `link_shell_command_output` then points the link at it. Output is never
   copied.
10. **Slash command** (`slash_command_from_command_tags`). Text that opens
    with `<command-name>` or `<command-message>` and holds a `<command-name>`
    tag. `command_name` and `arguments` are the contents of `<command-name>`
    and `<command-args>`, as typed; `arguments` is empty when there is no
    `<command-args>` tag. `command_type` is `local` when the name tag opens
    the entry (a command Claude Code runs itself; its output follows as
    `<local-command-stdout>`) and `prompt` when the message tag opens it (the
    command expands into a prompt, which follows as a meta entry and is not
    kept). The tag order separated the two in every transcript in the
    structure scan (Claude Code 2.1.205 to 2.1.326). Claude Code does not
    record which commands are built in; a plugin's commands have a `plugin:`
    prefix in their name.
11. **Typed prompt** (`is_typed_prompt`). Text that rule 8 allows, unless it
    begins with a harness wrapper tag (`<command-name>`, `<command-message>`,
    `<local-command-...>`, `<task-notification>`, `<bash-...>`,
    `<side-sessions-event>`), or rules 11a or 11b claim it, or there is
    neither text nor an image. `userType` is not used: it is `external` on
    every user entry.
11a. **Relayed prompt** (`is_relayed_prompt`). New in version 5. A prompt
    as in rule 11 whose `origin.kind` is `human` and which carries
    `textNotTyped: true`: the person's, but not typed into this prompt box
    (sent from another app, or a wake-up the person set). It is a
    `relayed_prompt`, never a `typed_prompt`. `wrapper` names the known
    prompt wrapper it opens with, if any (rule 11b).
11b. **Prompt an app composed** (`is_wrapped_prompt`). New in version 5. A
    prompt as in rule 11 whose text opens with a known prompt wrapper:
    `<wake`, `<artifact-view-context`, `<pasted_content` or
    `<create-pr-command`, the name followed by a space or `>` (some carry
    attributes). An app wrote the wrapper around, or in place of, what the
    person typed; the person sent it. `wrapper` is the tag's name. A tag
    that only begins the same way (`<wakeful>`) is not one.
12. **Prompt sent through the SDK** (`is_sdk_prompt`). An entry with no
    `origin`, a `turnOrigin` of `sdk`, not meta, not a compaction summary,
    not on a sidechain, and with prompt text as in rule 11: a program sent
    it. Whether that is the person is undecided (see below), so it is never a
    `typed_prompt`.
13. **Permission mode change** (`permission_mode_change_between_prompts`). A
    typed prompt whose `permissionMode` differs from the one on the last
    typed prompt that had one. Claude Code records the mode only on prompts,
    so the change is listed just before the prompt it was seen on, with that
    prompt's place and time; it happened some time after the previous
    prompt. Usually the person switched mode; approving a plan also leaves
    plan mode, and an agent can ask to enter it, so this kind is less certain
    than the others.

### Outside `user` entries

14. **Queued prompt** (`queued_prompt_from_attachment`). An `attachment` entry
    whose `attachment` has `type: queued_command`, `commandMode: prompt`,
    `origin.kind: human` and no `isMeta`: the person typed a prompt while the
    agent was working, and Claude Code handed it to the model mid-turn. It is
    not also written as a user entry. Text and images are read as for a typed
    prompt (rule 7 applies). `timestamp` is the attachment's own `timestamp`
    (when it was queued) when present. A queued prompt with no origin is not
    counted; in the scan those were all injected reminders.
15. **Blocked prompt** (`blocked_prompt_from_hook_warning`). A `system` entry
    with `subtype: informational` whose `content` begins "UserPromptSubmit
    operation blocked by hook": a hook, such as goodall's prompt gate,
    refused a prompt the person sent. No user entry is written. `text` is the
    `content` of the last `queue-operation` entry with `operation: enqueue`
    since the last user entry, then used up; it is empty if there was none.
    The hook's message is not kept. Any UserPromptSubmit hook, not only the
    prompt gate, produces this warning.

## Unfamiliar entries

Reported, with line number and a reason that names no content: a line that is
not JSON or not an object, an entry with no type or an unknown type, a user
entry with no message content, an unknown content block type, an unknown
`origin.kind` or `turnOrigin`, an unknown `permissionDecision.source`. Blank
lines are skipped. Parsing always carries on.

The known entry types were refreshed against a structure-only scan of local
transcripts from Claude Code 2.1.205 to 2.1.326 in November 2026: every type
seen there (including `session-owner`, `api-request`, `api-request-blob`,
`api-request-shape`, `atis-latch`, `cost-state`, `tools-used`, `last-prompt`,
`attachment`, `bridge-session`, `frame-link`, `pr-link`, `relocated`,
`worktree-state`, `permission-mode`) is known, and none was reported as
unfamiliar. Version 5 adds three bookkeeping types seen in December 2026:
`data-flow-records`, `derived-from` and `data-flow-incomplete`.

A side session's entries (no `origin`, `turnOrigin: host_synthetic`) are not
the person's and give no action; the actor labels say whose they are
([actor-label-rules.md](actor-label-rules.md), rule 4b').

## Counted again elsewhere

One Escape while a subagent runs can be recorded in the main transcript and in
the subagent's. Each file's parse keeps its own record; the merged list in
`goodall.attribution.human_activity` counts the act once (see
[human-action-categories.md](human-action-categories.md)).

## Looked for and not made a kind

- **Pasted images and attached documents.** Already counted as `image_count`
  on a prompt (`imagePasteIds` marks a pasted one); not a separate act.
- **Files mentioned with `@`.** `attachment` entries of type `file` may come
  from the person mentioning a file, but the entry does not say who caused
  it.
- **Files edited outside the agent.** `attachment` entries of type
  `edited_text_file` say a file changed outside the agent, which may be the
  person, a formatter or another agent.
- **Choosing a model.** Recorded as the `/model` slash command; no separate
  entry.
- **Compaction the person asked for.** Recorded as the `/compact` slash
  command, and the boundary's `compactMetadata.trigger` is `manual`.
- **Editing or rewinding the conversation.** No prompt in the scan shared a
  parent with another user entry, so no rewind was seen; not detected.

## Not detected in version 6

- **A copy whose original is not in the record.** Rule 0 reads one file, so
  a forked session's copied prompts are counted nowhere when the session it
  was forked from is missing.
- **One session kept in two project folders, read one file at a time.**
  Rule 0b counts each entry once wherever several transcripts are read
  together. `parse_human_actions` on one of the two files, and anything
  built from one session's files alone (such as a Scout transcript, one for
  each session file), still counts every entry that file holds.

- **Permission approvals before Claude Code 2.1.289**, which wrote no
  `permissionDecision`.
- **Interruptions between turns**, which leave nothing in a transcript.

## Undecided, waiting for evidence

- **Prompts a program sent** (`sdk_prompt`). A script may send a prompt on
  the person's behalf, or an automation may send one on its own. Whether that
  is the person is undecided until real results show how often it happens; it
  is kept apart, counted separately, and the actor labeler leaves its
  entries unmatched.
- **Who chose a `custom-title`.** Labeled `ai` for now (see
  [actor-label-rules.md](actor-label-rules.md)); the person can also type one.

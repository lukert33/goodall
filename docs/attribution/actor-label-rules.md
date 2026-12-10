# Actor labeling rules, version 4

These are the rules `goodall.attribution.actor_labels` uses to give every entry of one
Claude Code transcript an actor label: `human` (the person), `ai` (a model) or
`harness` (the software around the model). Each rule is one item in
`ACTOR_LABEL_RULES` in `src/goodall/attribution/actor_labels.py`. Change a rule there and
here in the same commit, and raise `ACTOR_LABEL_RULES_VERSION` (ADR 0004).

The person's actions are not detected here: rules 1 to 4a ask
`goodall.attribution.human_actions` (see [human-action-rules.md](human-action-rules.md))
which lines hold one, so the two derived records always agree. Raise this
version too when those rules change.

Everything here is provisional. Observed against Claude Code 2.1.x
transcripts in November 2026.

## What comes back

`label_transcript(path)` returns:

- `labels`: one `EntryLabel` per entry, in transcript order, with
  `line_number`, `entry_id` (the entry's `uuid`, or none), `entry_type` (the
  entry's `type`), `actor_label`, `rule_name`, `mixed`, `identity` and
  `initiated_by`.
- `unmatched`: one `UnmatchedEntry` per line no rule decided, with
  `line_number`, `entry_id`, `entry_type` and a `reason` that names no
  content: a line that is not JSON, nested too deep to read, or not an object, an entry with no type or
  an unknown type, or a known type no rule matched (with its `origin.kind`, if
  any).
- `rules_version` and `human_action_rules_version`.

Every non-blank line is in exactly one of the two lists. Blank lines hold no
entry and are skipped. Labeling always carries on past a bad line.

Lines are numbered by `goodall.attribution.transcript_lines`, the one reader
every rule and layer that gives a transcript line's number uses: the file
read as text with bad bytes replaced, counted from 1, a line ending at
`\n`, `\r\n` or a bare `\r`, and blank lines counted but holding no entry.

`summarize_labels(result)` counts entries per label, per rule (every rule
listed, zero when unused), mixed entries and unmatched entries.

## Three actors, with identity kept apart

There are three actor labels and only three: humans are humans, the harness
is the harness and agents are agents, whichever person, program or agent it
was inside each. Which one, when the raw entry says so, goes in `identity`
beside the label, as a tuple of `what:value` parts (`identity_of`):

- `model:<message.model>` on an `ai` assistant entry;
- `subagent:<agentId>` on an `ai` assistant entry on a sidechain;
- `peer:<name>` or `coordinator:<name>` on another agent's message, from
  `origin.name` or else `origin.from`.

Nothing is inferred: when the entry does not say, `identity` is empty. A
`human` entry never has one, because a transcript does not say which person
typed.

## Who asked for an entry

`initiated_by` is `human`, `ai`, `harness`, or empty when the record does not
make it clear. Each rule fixes it: `human` for the person's own actions (and
the marker closing a refusal), `ai` for tool results (the model called the
tool), a subagent's instructions and other agents' messages, `harness` for
injected entries, API errors, bookkeeping and unprompted titles and
summaries. A model's reply is left empty: what prompted it is not decided
here.

## Mixed entries

One entry gets one label: the actor who produced what the entry is for, its
**primary producer**. When the entry also holds words from another actor, it
is marked `mixed`. Whether a rule's entries are mixed is fixed by the rule, so
the list below says it for each. In version 4 the mixed entries are all
`human`: a typed or relayed prompt with harness reminders or an app's
wrapper around it, and the person's commands, decisions, refusals and
interruptions, which the harness writes up in its own tags and fixed words.

## Rules

Applied in order; the first rule that matches decides. Example shapes are
synthetic and trimmed to the keys the rule looks at.

0. **`entry_copied_from_another_session`** → `harness`, `initiated_by`
   empty. New in version 4. A forked or side session's transcript begins
   with copies of its parent's entries, `uuid` and all, each still naming
   the parent's `sessionId`. Such a copy is labeled here, and whoever wrote
   the original is labeled in the parent's transcript, so the person's
   prompts are counted once. A transcript's own session is the one its file
   is named for (`<session id>.jsonl`), or, for a subagent's transcript,
   the folder above `subagents/`. When no entry in the file names that
   session (a renamed file), no entry is taken for a copy. Every entry
   type, not only prompts, is matched here, so a copy is never counted as
   what its original was. An entry of a type no rule knows, and a prompt
   sent through the SDK, are set aside just before this rule; a copied SDK
   prompt still counts once, because human actions skip copies. Decided by
   `goodall.capture.claude_family` (`is_copied_from_another_session`),
   which the backfill's inventory also uses to pass over copies.

   `{"type":"user","sessionId":"<the parent session's id>","uuid":"<the original's uuid>",...}` in `<fork session id>.jsonl`

1. **`person_typed_prompt`** → `human`. The person typed this prompt, and the
   harness added nothing. Decided by `goodall.attribution.human_actions` (typed prompt).

   `{"type":"user","message":{"content":"Please write an example function."}}`

2. **`person_typed_prompt_behind_harness_context`** → `human`, mixed. As
   rule 1, but the text begins with `<system-reminder>` blocks the harness put
   in front. The person's words are why the entry exists.

   `{"type":"user","message":{"content":[{"type":"text","text":"<system-reminder>...</system-reminder>"},{"type":"text","text":"Make it return a number."}]}}`

2a. **Prompts relayed or composed by an app** → `human`, `initiated_by`
   `human`. New in version 4. Decided by `goodall.attribution.human_actions`
   (`relayed_prompt` and `wrapped_prompt`).

   | rule | entry | mixed |
   |---|---|---|
   | `person_prompt_relayed` | `origin.kind` `human` and `textNotTyped: true`, with nothing around the text | no |
   | `person_prompt_relayed_inside_app_text` | as above, inside a known prompt wrapper (`<wake ...>`) or behind reminder blocks | yes |
   | `person_sent_prompt_an_app_composed` | a prompt from the person opening with `<artifact-view-context`, `<pasted_content`, `<create-pr-command` or `<wake` | yes: the app wrote the wrapper and what it holds |

   `{"type":"user","origin":{"kind":"human"},"textNotTyped":true,"message":{"content":"An example prompt sent from another app."}}`

3. **`person_rejected_tool_call`** → `human`, mixed. The person refused a tool
   call. The harness wrote the result, but the decision, and any feedback, is
   the person's. Since version 3 (human-action rules version 3) this also
   covers a result whose text is not recognized but whose
   `permissionDecision` has source `user_reject`.

   `{"type":"user","message":{"content":[{"type":"tool_result","is_error":true,"content":"The user doesn't want to proceed with this tool use. ... the user said:\nKeep the file."}]}}`

4. **`person_interrupted`** → `human`, mixed. The person stopped the agent.
   The harness recorded it as a fixed marker or a canceled tool result.

   `{"type":"user","message":{"content":[{"type":"text","text":"[Request interrupted by user]"}]}}`

4a. **The person's other actions** → `human`. One rule per kind of human
   action, each decided by `goodall.attribution.human_actions`, each named for what the
   person did so labels can be regrouped with the actions:

   | rule | human action kind | mixed | why mixed |
   |---|---|---|---|
   | `person_ran_shell_command` | `shell_command` | yes | wrapped in harness tags, often with the output |
   | `person_typed_slash_command` | `slash_command` | yes | name and arguments wrapped in harness tags |
   | `person_approved_tool_call` | `tool_call_approval_once`, `tool_call_approval_always` | yes | the entry also holds the tool's result |
   | `person_dismissed_permission_prompt` | `permission_prompt_dismissal` | yes | the harness wrote the refusal |
   | `person_answered_question` | `question_answer` | yes | also holds the model's questions |
   | `person_approved_plan` | `plan_approval` | yes | the harness wrote the approval up |
   | `person_queued_prompt` | `queued_prompt` (an `attachment` entry) | no | |
   | `person_prompt_blocked_by_hook` | `blocked_prompt` (a `system` entry) | yes | the hook's warning |

   A tool result carrying an approval is labeled `human`, not `harness`,
   because the entry exists only because the person let the call run; most of
   its words are the tool's output, which is why it is mixed.

4b. **`another_agent_sent_message`** → `ai`. A user entry whose `origin.kind`
   is `peer` (an agent in another Claude session) or `coordinator` (an agent
   coordinating this one). Such entries are usually `isMeta`, so this rule
   comes before rule 9. `identity` names the sender when the origin does.

   `{"type":"user","isMeta":true,"origin":{"kind":"peer","name":"example-peer"},"message":{"content":"..."}}`

4b'. **Side sessions.** New in version 4. A user entry with no `origin` and
   a `turnOrigin` of `host_synthetic`, which Claude Code writes for a side
   session. Only the opening tag is tested; the text is never stored.

   | rule | entry | label | initiated_by |
   |---|---|---|---|
   | `harness_reported_side_session_event` | text begins with `<side-sessions-event>` | `harness` | `harness` |
   | `agent_started_side_session` | any other text that opens with no harness wrapper | `ai` | `ai` |

   The same `<side-sessions-event>` report sent with `turnOrigin: sdk` is
   the harness's too: since human-action rules version 5 the tag is a
   harness wrapper, so it is not an SDK prompt and rule 9 labels it.

   `{"type":"user","turnOrigin":"host_synthetic","message":{"content":"<side-sessions-event>...</side-sessions-event>"}}`

4c. **Titles and compaction summaries** → `ai`. **A chosen direction, open
   to revision** like everything about attribution: the label says who chose
   the words, and `initiated_by` says who asked for them, so harness-initiated
   model text can be left out of counts of task work.

   | rule | entry | initiated_by |
   |---|---|---|
   | `model_summarised_conversation_when_asked` | `isCompactSummary` user entry after a `compact_boundary` with `compactMetadata.trigger: manual` | `human` (the person ran `/compact`, itself a `person_typed_slash_command`) |
   | `model_summarised_conversation_unprompted` | as above, trigger `auto` | `harness` |
   | `model_summarised_conversation` | a summary with no boundary just before it | empty |
   | `model_titled_session` | an `ai-title` entry | `harness` |
   | `session_title_recorded` | a `custom-title` entry | empty: an app's own title or one the person typed |

   A boundary's trigger applies only to the summary straight after it. These
   rules come before rule 9, which would otherwise claim a summary.

5. **`harness_wrote_assistant_entry`** → `harness`. An assistant entry Claude
   Code wrote without calling a model: `message.model` is `<synthetic>` or
   `isApiErrorMessage` is true (API errors, for example). Must come before
   rule 6.

   `{"type":"assistant","isApiErrorMessage":true,"message":{"model":"<synthetic>","content":[...]}}`

6. **`model_wrote_assistant_entry`** → `ai`. Any other assistant entry with
   message content: the model's words, its thinking, or the tool calls it
   chose. Subagents' assistant entries (sidechains) count too.

   `{"type":"assistant","message":{"model":"example-model","content":[{"type":"text","text":"..."}]}}`

7. **`harness_returned_tool_results`** → `harness`. A user entry carrying tool
   results that rules 3 and 4 did not claim: the harness ran the tool and
   reported back.

   `{"type":"user","message":{"content":[{"type":"tool_result","is_error":false,"content":"File written."}]}}`

8. **`interruption_marker_closing_a_rejection`** → `harness`. The
   interruption marker Claude Code writes straight after a refusal.
   `goodall.attribution.human_actions` counts it as part of the refusal, not a second act
   by the person, so it is the harness closing the refusal.

   `{"type":"user","parentUuid":"<the refusal's uuid>","message":{"content":[{"type":"text","text":"[Request interrupted by user for tool use]"}]}}`

9. **`harness_injected_user_entry`** → `harness`. A user entry the harness
   wrote in the person's place: `isMeta` or `isCompactSummary` true,
   `origin.kind` of `task-notification`, text beginning with a wrapper tag
   (`<command-name>`, `<local-command-stdout>`, `<bash-input>` and the others
   in `claude_code_markers()`), or text that is only reminder blocks.

   `{"type":"user","isMeta":true,"message":{"content":"<local-command-caveat>...</local-command-caveat>"}}`

10. **`agent_instructed_subagent`** → `ai`. A sidechain user entry with text
    and no tool results, from no origin or a `human` origin: the main agent's
    model wrote these instructions to start a subagent.

    `{"type":"user","isSidechain":true,"message":{"content":"Example instructions for a subagent."}}`

11. **`bookkeeping_entry`** → `harness`. Any other known entry type
    (`attachment`, `system`, `file-history-snapshot`,
    `queue-operation` and the rest of `known_entry_types`): Claude Code keeps
    track of the Claude session, and no one says anything in it.

    `{"type":"file-history-snapshot","messageId":"...","snapshot":{}}`

A `user` or `assistant` entry no rule matches (one with no message content,
for example) is reported as unmatched, not guessed.

A prompt a program sent through the SDK (human action kind `sdk_prompt`) is
reported as unmatched before any rule is tried, with the reason "prompt sent
through the SDK: whether that is the person is undecided". See "Undecided,
waiting for evidence" in [human-action-rules.md](human-action-rules.md).

## Known to be wrong or unknowable in version 4

- **A copy whose original is missing.** Rule 0 assumes the session a
  transcript was forked from is in the record too. When it is not (left
  out of a backfill, or deleted), the person's prompts in the copied part
  are counted nowhere. The rule cannot tell, since it reads one file.
- **The same session in two project folders.** When Claude Code keeps one
  session's transcript under two project folders, both files are named for
  that session, so rule 0 takes neither for a copy, and each file's labels
  label every entry it holds: labeling reads one file at a time. Where
  goodall reads several transcripts together (the timeline, the backfill's
  preview timeline, `human_actions_in_time_range`), each entry is counted
  once, from the file first by path: human-action rule 0b
  ([human-action-rules.md](human-action-rules.md)). That rule leaves one
  file's labels as they were, so these rules stay at version 4.
- **Who sent a relayed prompt** (rule 2a). `textNotTyped` says the words
  were not typed into this prompt box; the origin says the person. Neither
  says where the words came from, or whether the person wrote them or only
  sent them on (a wake-up they set earlier, text they pasted).
- **Who an agent starting a side session is** (rule 4b'). The entry names
  no agent, so `identity` is empty.

- **`custom-title`** entries are labeled `ai` (rule 4c), but may record a
  name the person typed when renaming a Claude session; the entry does not
  say which, so `initiated_by` is empty.
- **Messages from other sessions or a coordinator** (`origin.kind` `peer` or
  `coordinator`) are labeled `ai` (rule 4b). The entry does not prove that
  no person typed the message in the other session; the owner's direction is
  that what arrives from another agent is an agent's.
- **Unfamiliar parts of a labeled entry** (an unknown content block beside a
  tool result, for example) do not change its label; `goodall.attribution.human_actions`
  reports them in its own `unfamiliar_entries`.
- **Which person.** A `human` label never names a person: a transcript does
  not say who typed. It is the person at this eval account, with no claim
  that it is the contributor who usually uses it.

## The Codex family (rules version 6)

Codex's rollout files get actor labels from their own short list of rules,
`CODEX_ACTOR_LABEL_RULES` in `src/goodall/attribution/actor_labels_codex.py`,
version `CODEX_ACTOR_LABEL_RULES_VERSION` (the timeline's
`codex_actor_label_rules_version`). Change a rule there and here in the same
commit, and raise that version. They label each `response_item` record, and
each `compacted` record; the first rule that fits decides.

A thread's own `session_meta` is the first one in its rollout file. A
subagent's rollout holds its own `session_meta` first and then its
parent's, whose `thread_source` is `user`; version 2 read the last one, so a
subagent's prompts after the parent's record could be labeled `human`.
Version 3 reads only the first, and also counts a `source` that names a
subagent.

0. `codex_replayed_from_parent`: new in version 6. Any `response_item` or
   `compacted` record whose top-level `ordinal` is below the
   `subagent_history_start_ordinal` in its rollout's own `session_meta`:
   the parent's history, replayed into a subagent's rollout when it was
   spawned. `harness`, whatever the record is, so a prompt the person typed
   in the parent, and the model's work there, are counted once, in the
   parent's rollout. It matches the Claude family's rule 0
   (`entry_copied_from_another_session`). Timeline rule 11 for the Codex
   family (`docs/attribution/timeline.md`) says how the start is found and
   what it cannot know.
1. `codex_developer_message`: role `developer`, or `additional_tools`. `harness`.
2. `codex_injected_context`: a user message whose every text begins with
   `# AGENTS.md instructions` or `<environment_context>`. `harness`.
3. `codex_typed_prompt`: any other user message, in a thread whose own
   `session_meta` has the `originator` `codex-tui` or `Codex Desktop` and
   says no agent started it: its `thread_source` is not `subagent`, and its
   `source` does not name a subagent (an object with a `subagent` key, or a
   string beginning `subagent`). `human`.
4. `codex_scripted_prompt`: any other user message (`codex_exec`, a subagent,
   or an originator goodall has not met). No actor: whether a person wrote
   it is undecided, as for a Claude SDK prompt.
5. `codex_model_output`: an assistant message, `reasoning`, `custom_tool_call`,
   and from version 5 `function_call` (such as `spawn_agent`). `ai`.
6. `codex_agent_message`: new in version 4. An `agent_message`: a message
   another agent of the same run sent this thread, with agent paths as its
   `author` and `recipient`. `ai`.
7. `codex_compaction`: new in version 4. A `compacted` record (not a
   `response_item`): Codex replaced the thread's history with a model's
   summary. `ai`, as Claude's compaction summary is: a model chose the
   words.
8. `codex_tool_output`: `custom_tool_call_output`, and from version 5
   `function_call_output`. `harness`.
9. `codex_unfamiliar_item`: any other `response_item` type. No actor.

What these cannot know:

- **Who typed in a `codex_exec` thread.** Only `codex_exec` threads were
  observed (2026-12-03). A script and a person at a terminal look the same.
- **Whether another application's threads are interactive.** `Codex Desktop`
  (the ChatGPT app's Codex) is listed because its main threads were seen with
  `thread_source` `user` (2026-12-05 and 2026-12-07); `codex-tui` because an
  earlier hand test saw it. Any other `originator` gets no actor until a rule
  lists it. Its prompts could have been sent by a script through the app; the
  record does not tell.
- **Text typed after injected text in one message.** A message is judged by
  its texts as a whole: one text that is not injected makes it a prompt.
- **`metadata.client_authored`** was false on every record, typed prompts
  included, so no rule reads it.
- **Approvals, refusals and interruptions** are not read yet.
- **What started a compaction.** The `compacted` record does not say
  whether a person asked for it or Codex compacted on its own, so
  `codex_compaction` has no `initiated_by`, unlike Claude's rules.
- **What a replayed record was in the parent.** `codex_replayed_from_parent`
  does not say whether the original was the person's prompt or the model's:
  that is decided in the parent's rollout, which may not have been copied.
- **Which agent sent an agent message.** Only that another agent did: its
  `author` path is neither read nor kept.

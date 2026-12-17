# Session words rules

Rules version: **3** (`SESSION_WORDS_RULES_VERSION` in
`src/goodall/attribution/session_words.py`). Change a rule and the version
in the same edit.

These rules decide which of one agent session's words goodall reads, in
place, for the insights command (ADR 0048): the prompts the person wrote
and the replies the agent wrote, in order, with each tool call named and
nothing a tool was given or gave back. They read one Claude session, Codex
thread or Antigravity conversation from the agent app's own folder in this
macOS user account, open each file only for reading, and copy or keep
nothing (invariant 2). Redaction, the size limit and what is handed over
are the insights command's.

A turn is one of three kinds: `prompt` and `reply`, each with its words,
and `tool_call`, with the tool's name only.

## Claude Code and Codex

The reader takes the timeline's own entries for the session
(`docs/attribution/timeline.md`), with their actor labels
(`docs/attribution/actor-label-rules.md`), and reads words only at the
place an entry points to. Which line is the person's prompt is decided by
those labels, not here.

1. **A prompt** is an entry of kind `typed_prompt`, `queued_prompt` or
   `wrapped_prompt` whose actor is `human`. For Claude Code its words are
   the prompt's text as the human actions read it
   (`docs/attribution/human-action-rules.md`): less the reminders the
   harness puts in front of it, and for a queued prompt, from the
   attachment that holds it. For Codex they are every block of words in
   the line's message, less a block that starts with
   `<environment_context>` or `# AGENTS.md instructions`. A refused prompt
   (`blocked_prompt`) is not one, because the agent never received it, and
   nor is a relayed, SDK or scripted prompt, which a person did not write.

   **1a. A Claude slash command** the person typed (an entry of kind
   `slash_command` whose actor is `human`) is a prompt when they typed
   arguments after its name. Its words are the command's name and its
   arguments, as the human actions read them ("/review the login page").
   The prompt the command expands into is the command author's, and a
   local command's output is the app's, so neither is given. A slash
   command with no arguments has no words of the person's beyond its
   name, and is left out without a count.
2. **What the harness wrote inside a prompt is taken out**, wherever it
   is: each span from `<tag>` to `</tag>` for the tags in
   `HARNESS_TAG_NAMES` (reminders, a slash command's name, arguments and
   output, shell input and output, task notifications, what an IDE adds,
   and what Codex writes around a prompt). A span that never closes is
   taken out to the end. A prompt with nothing left is not given. A slash
   command's arguments are given by rule 1a, not read from this span.
3. **A reply** is an entry of kind `message_text` whose actor is `ai`. Its
   words are its own content block.
4. **A tool call** is an entry of kind `tool_call` whose actor is `ai`. It
   is named as the timeline names it, from goodall's list of tools;
   any other tool is `other_tool`, and an MCP tool `mcp_tool`.

   **4a. A Codex thread that begins at a fork** (new in version 3): when
   the timeline gives the thread an entry of kind
   `forked_from_thread_not_in_timeline` (timeline Codex family rule 13),
   the words' `begins_at_fork` is true, and false otherwise. The thread
   was made with `codex fork`, and its turns begin at the fork: the part
   before it, with the thread's first prompt, is in the thread it was
   forked from. These rules read one thread only, so every such fork is
   marked, even when the thread it was forked from is in the same folder.
5. **Left out, and counted** in `left_out`: reasoning (`thinking`
   entries), records copied from another session (actor-label rules
   `entry_copied_from_another_session` and `codex_replayed_from_parent`,
   which are given where they were first written), a subagent's lines kept
   in the session's own transcript (`isSidechain`), and a prompt or reply
   whose words cannot be found where its entry points. Everything else is
   left out without a count: tool results, bookkeeping lines, and what the
   person did that has no words of its own.

Rules 1, 1a, 3, 4 and the counts of rule 5 choose what is given in one
place (`chosen_turns`). The Scout export makes its choice through the same
function when it puts a note in place of words that were given
(`docs/export/scout-export.md`), so what these rules give and what the
export leaves out are always the same words.

A Claude session is read from its own transcript only. Its subagents'
transcripts are not read, and nor are their lines in its own: their
prompts were written by the main agent, and what they found reaches it as
a tool result.

## Antigravity

No actor-label rule covers Antigravity yet (goodall-fs9.36), so these
rules read each step's `source` and `type` themselves. Steps are read as
the preview timeline reads them (`docs/attribution/timeline.md`,
Antigravity rule 1): the whole transcript first, then its chunks, each
step once.

6. **A prompt** is a step whose `source` is `USER_EXPLICIT` and whose
   `type` is `USER_INPUT`. Its words are its `content`.
7. **A reply** is a step whose `source` is `MODEL` and whose `type` is
   `PLANNER_RESPONSE`, when its `content` holds words.
8. **A tool call** is each entry of such a step's `tool_calls` that has a
   `name`, named as the step writes it, after the reply's words. Its
   `args` are never read. Antigravity has no list of tools in goodall
   yet, so an MCP tool's name, which may name its server, is given as
   written.
9. **Left out, and counted**: a reply step's `thinking` (as reasoning),
   a prompt step with no words, and every other step (`SYSTEM_MESSAGE`,
   `GENERIC`, `ERROR_MESSAGE`, and any `source` or `type` not named above).
10. **Order**: steps are ordered by time, and steps in the same second by
    `step_index`, since a step read from a chunk and one from the whole
    transcript have line numbers that cannot be compared.

## What these rules cannot know

- Which slash commands with no arguments a person ran, from these rules:
  the timeline has them, and these words do not.
- Whether a slash command's arguments were meant for the model: a local
  command's (`/model example-model`) are given as typed, like any other.
- Whether a person typed a prompt or pasted it, or wrote it at all when a
  program sent it in their name: rule 1 trusts the actor labels, which say
  what they cannot know in their own doc.
- Whether an Antigravity `USER_EXPLICIT` step was typed by the person. It
  is the only sign Antigravity writes.
- What Antigravity's `GENERIC` steps hold. They are left out until a rule
  can say.
- Anything said in a subagent, a tool's output, or reasoning, which may
  hold most of what an agent did.
- Harness text inside a prompt in a tag not in `HARNESS_TAG_NAMES`, or in
  none: rule 2 is a list of what goodall has seen, and the insights
  command's redaction runs after it.
- Whether a Codex message that the actor labels call the person's was
  written by Codex instead, under a tag goodall has not seen.

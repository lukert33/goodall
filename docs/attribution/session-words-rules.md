# Session words rules

Rules version: **1** (`SESSION_WORDS_RULES_VERSION` in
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
   `wrapped_prompt` whose actor is `human`. Its words are every block of
   words in the line's message, less the blocks the harness added, which
   start with `<system-reminder>`, `<environment_context>` or
   `# AGENTS.md instructions` (as the work block summary reads them). A
   refused prompt (`blocked_prompt`) is not one, because the agent never
   received it, and nor is a relayed, SDK or scripted prompt, which a
   person did not write.
2. **A reply** is an entry of kind `message_text` whose actor is `ai`. Its
   words are its own content block.
3. **A tool call** is an entry of kind `tool_call` whose actor is `ai`. It
   is named as the timeline names it, from goodall's list of tools;
   any other tool is `other_tool`, and an MCP tool `mcp_tool`.
4. **Left out, and counted** in `left_out`: reasoning (`thinking`
   entries), records copied from another session (actor-label rules
   `entry_copied_from_another_session` and `codex_replayed_from_parent`,
   which are given where they were first written), and a prompt or reply
   whose words cannot be found where its entry points. Everything else is
   left out without a count: tool results, bookkeeping lines, and what the
   person did that has no words of its own.

A Claude session is read from its own transcript only. Its subagents'
transcripts are not read: their prompts were written by the main agent,
and what they found reaches it as a tool result.

## Antigravity

No actor-label rule covers Antigravity yet (goodall-fs9.36), so these
rules read each step's `source` and `type` themselves. Steps are read as
the preview timeline reads them (`docs/attribution/timeline.md`,
Antigravity rule 1): the whole transcript first, then its chunks, each
step once.

5. **A prompt** is a step whose `source` is `USER_EXPLICIT` and whose
   `type` is `USER_INPUT`. Its words are its `content`.
6. **A reply** is a step whose `source` is `MODEL` and whose `type` is
   `PLANNER_RESPONSE`, when its `content` holds words.
7. **A tool call** is each entry of such a step's `tool_calls` that has a
   `name`, named as the step writes it, after the reply's words. Its
   `args` are never read.
8. **Left out, and counted**: a reply step's `thinking` (as reasoning),
   a prompt step with no words, and every other step (`SYSTEM_MESSAGE`,
   `GENERIC`, `ERROR_MESSAGE`, and any `source` or `type` not named above).

## What these rules cannot know

- Whether a person typed a prompt or pasted it, or wrote it at all when a
  program sent it in their name: rule 1 trusts the actor labels, which say
  what they cannot know in their own doc.
- Whether an Antigravity `USER_EXPLICIT` step was typed by the person. It
  is the only sign Antigravity writes.
- What Antigravity's `GENERIC` steps hold. They are left out until a rule
  can say.
- Anything said in a subagent, a tool's output, or reasoning, which may
  hold most of what an agent did.
- The order of Antigravity steps written in the same second other than by
  the line they are on, since its times are to the whole second.

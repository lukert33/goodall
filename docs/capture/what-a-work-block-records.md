# What a work block records, for the Claude family

**This is the design goodall is working toward, and part of it is not
built.** It was agreed with the owner on 2026-12-04 (goodall-css, ADR
0034). "What is built" below says how today differs. Change this file in
the same pull request as the behavior.

The rule: goodall records what happens during a work block, and not what
happens when no work block is recording. It copies only files that belong
to one agent session, and it copies what an agent was given at the moment
it was given.

```mermaid
flowchart TB
    classDef recorded fill:#E1F5EE,stroke:#0F6E56,color:#085041
    classDef later fill:#E1F5EE,stroke:#0F6E56,color:#085041,stroke-dasharray:5 3
    classDef left_out fill:#F1EFE8,stroke:#5F5E5A,color:#444441

    subgraph before["Before the work block"]
        direction LR
        a_prompt["Prompt in conversation A"] --> a_prompt_out["Not recorded"]:::left_out
        a_note["A writes a memory note"] --> a_note_out["Not recorded"]:::left_out
    end

    subgraph block["Work block: goodall is recording"]
        direction LR
        b_start["Conversation B starts,<br/>and Claude Code loads the memory index"] --> b_start_out["Memory index copied,<br/>as it stands at that moment"]:::later
        b_talk["Prompts and replies in B"] --> b_talk_out["B's transcript,<br/>copied when the work block ends"]:::recorded
        b_read["Agent reads a memory file"] --> b_read_out["In B's transcript,<br/>with the file's text then"]:::recorded
        b_edit["Agent edits a memory file"] --> b_edit_out["B's transcript and file-edit backup:<br/>the new text and the old"]:::recorded
        a_again["Conversation A is continued<br/>with one more prompt"] --> a_again_out["A's transcript, whole,<br/>the earlier prompt included"]:::recorded
    end

    subgraph after["After the work block ends"]
        direction LR
        c_prompt["Prompt in conversation C"] --> c_prompt_out["Not recorded"]:::left_out
    end

    before --> block --> after
```

Green is recorded. Gray is not recorded. A dashed green border is recorded
only once the step that copies the memory index is built.

## The two things that shape it

- **Raw records stay verbatim** (ADR 0003). A copy is never cut, so a
  conversation continued in a work block is copied whole, including the
  part from before. This is the one way something from outside a work block
  reaches the record.
- **The memory index is copied by a hook.** Claude Code loads a project's
  `MEMORY.md` into a conversation by itself, with no tool call. Its
  transcript keeps the text it sent (see "What was looked at"), but that
  text may be cut, and a transcript is copied only when the work block
  ends. Goodall's hook for the start of a conversation, which runs only
  while a work block is active, is where the copy is taken. A conversation
  that began before the work block has its copy taken at its first prompt
  inside it. When exactly to take the copy is goodall-fs9.52 ("Decide:
  record the memory index at the moment Claude Code loads it"). A memory
  file the agent never opened was not seen by it, and is not copied.

## What is built

| Part of the design | Built? |
|---|---|
| A conversation with a record inside the work block is copied whole, with its file-edit backups | Yes |
| Claude Code's prompt history (`history.jsonl`) is not copied | Yes, since 2026-12-04 |
| A project's `MEMORY.md` and `memory/` are not copied when a work block ends | Yes, since 2026-12-04 |
| The memory index is copied when a conversation starts or continues in a work block | No (goodall-fs9.48). When to take the copy is goodall-fs9.52 ("Decide: record the memory index at the moment Claude Code loads it"), and taking it is goodall-fs9.54 ("Copy the memory index from SessionStart and the prompt gate") |
| The timeline marks each time memory was accessed | Partly, since timeline rules version 9: each `Read`, `Write` and `Edit` of a memory file is marked on its tool call and result (`docs/attribution/timeline.md`, Claude family rule 7, which lists what it cannot see). Showing what the memory held is goodall-7cs.2 ("Decide where the text an agent's memory held may be shown") |

ActivityWatch, for an eval that includes it, is copied by work block too:
each copy holds only what it recorded between one work block's start and
its end, in either account mode (goodall-g2g, decided by the owner on
2026-12-15; ADR 0016 as amended that day). Before that, a dedicated
account's copy held everything since the last one, which took in the
evening after a work block and the minutes from sign-in to the next.
Those copies stay as they are. How the copies are laid out is in
[activitywatch-rules.md](../attribution/activitywatch-rules.md).

The Antigravity and Codex families copy only files that belong to one
conversation already, and goodall has no hook in either that could copy
what they load by themselves.

A work block's record names the agent sessions of every family that
belong to it: `claude_session_ids` and `antigravity_conversation_ids` from
what hooks told goodall while it ran, and `codex_thread_ids` from what
goodall found as it ended, since Codex tells goodall nothing while a work
block runs ([record-schemas.md](record-schemas.md)).

## What was looked at

On 2026-12-04, in one account's own Claude config folder, counting only:
of 24 conversations that used no tool on a memory file, 23 held none of
the memory's text, while every read, write or edit of a memory file by a
tool was in its conversation's transcript.

On 2026-12-17, a test by hand with Claude Code 2.1.326 and throwaway
projects (goodall-fs9.51) showed:

- A new conversation gets `MEMORY.md` and nothing else from `memory/`: a
  file the index links to stayed out. The index is cut at 200 lines or
  25,000 bytes, at the end of a line, and a warning says how much was cut.
- The transcript keeps the index as sent, cut the same way: an
  `attachment` entry of type `instructions` whose file has type `AutoMem`,
  and again in an `api-request-blob` entry. Version 2.1.274 wrote the
  attachment too.
- Claude Code reads the index when it launches, before its SessionStart
  hooks run, and sends it with the first prompt. A change made after that
  reaches the conversation at the next prompt as a note that the file
  changed on disk, and the first copy stays in context.
- A resumed conversation (`--resume`, `--continue`) gets a new copy only
  when the file changed, marked as replacing the earlier one, which stays
  in context. After `/compact` or `/clear`, the next prompt gets the index
  as it stands then.
- A conversation in a git worktree gets the main checkout's memory, while
  its transcript goes in the worktree's own project folder.
- The setting `autoMemoryDirectory` moves the memory folder, from
  `--settings` and also from a trusted folder's `.claude/settings.json`.
  The setting `autoMemoryEnabled: false`, or `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1`,
  turns it off, and no index is loaded.

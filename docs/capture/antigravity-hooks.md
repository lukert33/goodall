# Antigravity hooks for goodall

Antigravity runs `goodall hook antigravity <event>` when each of its hooks
fires: the Antigravity desktop app, `agy` (its command-line tool) and the
Antigravity IDE all read the same hooks file. This page shows that file.
`goodall onboard --answers` installs it for you, beside any other hooks
there ([answers-file.md](../setup/answers-file.md)); this page is also for a person
setting up an eval account by hand. The Claude Code counterpart is
[claude-code-hooks.md](claude-code-hooks.md).

## What each hook does

| Event | What goodall does | Can it stop Antigravity? |
| --- | --- | --- |
| `PreInvocation` | Runs before each model call. On the first call after a prompt (`invocationNum` 0) it is the prompt gate: with a work block active it records a heartbeat naming the conversation and the prompt goes through; otherwise it refuses the prompt before the model is called and says what to do, usually to choose Record work block from goodall's menu bar icon or run `goodall start`. On later calls in the same turn it only records a heartbeat, so a turn already let through can finish. | Yes: it refuses the prompt. |
| `SessionStart` | Records a heartbeat when a conversation starts. | Never. |
| `PostToolUse` | Records a heartbeat after each tool call. | Never. |
| `Stop` | Records a heartbeat when the agent finishes a turn. | Never. |

Heartbeats are recorded only while a work block is active. The work block's
record lists the conversations they named, in `antigravity_conversation_ids`
([record-schemas.md](record-schemas.md)). In mixed account mode the gate is
off, as for Claude Code (ADR 0021).

Hooks copy nothing. Antigravity's conversations are copied when a work
block ends, whether or not the hooks ran ([source-applications.md](source-applications.md)).

## What to know before relying on the gate

Each of these was seen in Antigravity 2.35.2 on 2026-12-01.

- **The gate fails open.** Antigravity acts only on the JSON a hook prints.
  A hook that cannot be started, exits with an error, prints anything else,
  or takes longer than its timeout (30 seconds by default) is passed over,
  and the prompt goes through, after a retry Antigravity shows as "model
  unavailable". Goodall's hook catches its own errors and refuses on them,
  but if goodall cannot run at all, Antigravity prompts are not gated. Run
  `goodall doctor` after any change to the account.
- **A refused prompt stays in the conversation.** Gemini reads it along
  with the next prompt that goes through, so the refusal asks you to send
  the prompt again in a new conversation once goodall is recording. The
  refused prompt is in the copied conversation all the same.
- **A refused first prompt still gets a title.** Antigravity names a new
  conversation from its first prompt, with a model, even when the hook
  refuses that prompt, so the prompt still leaves the Mac.
- **Only the account's own hooks file counts.** A project's
  `.agents/hooks.json` applies only inside that project.

## The file

Antigravity's hooks file is `~/.gemini/config/hooks.json`. It is a table of
named entries; goodall's is the one named `goodall`. Add it beside any
entries already there, and replace `/Users/ada/.local/bin/goodall` with the
full path that `command -v goodall` prints in the eval account. A full path
is used because Antigravity runs hooks without the folders a terminal adds
to `PATH`.

```json
{
  "goodall": {
    "PreInvocation": [
      { "type": "command", "command": "/Users/ada/.local/bin/goodall hook antigravity PreInvocation" }
    ],
    "SessionStart": [
      { "type": "command", "command": "/Users/ada/.local/bin/goodall hook antigravity SessionStart" }
    ],
    "PostToolUse": [
      { "matcher": "*", "hooks": [{ "type": "command", "command": "/Users/ada/.local/bin/goodall hook antigravity PostToolUse" }] }
    ],
    "Stop": [
      { "type": "command", "command": "/Users/ada/.local/bin/goodall hook antigravity Stop" }
    ]
  }
}
```

Do not add goodall to `PreToolUse`: Antigravity takes a `PreToolUse` answer
that makes no decision as a refusal, and would block every tool.

## Checking it

`goodall doctor` checks, under "Antigravity", that the file has goodall's
entry with a hook on each event above and that it is not turned off with
`"enabled": false`. It warns rather than fails, because goodall cannot tell
whether Antigravity is used in the account.

In the eval account, with no work block active, send Antigravity any
prompt. It should be refused with a message telling you to choose Record
work block from goodall's menu bar icon, or run `goodall start`. Do either,
open a new conversation, send the prompt again,
and it should go through; `goodall status --json` then lists the
conversation under `antigravity_conversation_ids`.

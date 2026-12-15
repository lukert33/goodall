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
| `PreInvocation` | Runs before each model call. On the first call after a prompt (`invocationNum` 0) it is the prompt gate: with a work block active it records a heartbeat naming the conversation and the prompt goes through; otherwise it refuses the prompt before the model is called and says what to do, usually to choose Record work block from goodall's menu bar icon or run `goodall start`. After you chose to pause or stop, and until you record again, it lets the prompt through and records nothing, as Claude Code's gate does ([claude-code-hooks.md](claude-code-hooks.md)). On later calls in the same turn it only records a heartbeat, so a turn already let through can finish. | Yes: it refuses the prompt. |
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

- **A broken goodall never holds up a prompt.** Antigravity acts only on
  the JSON a hook prints. A hook that cannot be started, exits with an
  error or prints anything else is passed over only after retries that
  Antigravity shows as "model unavailable", for minutes. So goodall's hook
  command prints `{}`, which lets the prompt through, whenever goodall is
  missing, fails or takes longer than 5 seconds, and goodall itself lets a prompt through with a notice
  when it is not set up or hits an unexpected problem. Only goodall,
  running and finding no work block, refuses a prompt. Then nothing is
  gated, so run `goodall doctor` after any change to the account.
- **The hooks-off file turns goodall's hooks off.** While
  `~/.config/goodall/hooks-off` exists, every goodall hook answers `{}` at
  once, here and in Claude Code ([claude-code-hooks.md](claude-code-hooks.md#when-goodall-itself-is-missing-or-broken)).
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
entries already there. It names goodall where the administrator install
puts it, `/usr/local/goodall/bin/goodall`; if goodall is installed somewhere
else, put the full path that `command -v goodall` prints in the eval
account in its place. A full path is used because Antigravity runs hooks
without the folders a terminal adds to `PATH`.

Each command is a short `/bin/sh` script around `goodall hook antigravity
<event>` that answers `{}` when goodall is missing, fails, takes longer than
5 seconds, or the hooks-off file exists. Only `PreInvocation` is shown in full; each of the others is
the same command with its own event's name at the end:

```json
{
  "goodall": {
    "PreInvocation": [
      { "type": "command", "command": "/bin/sh -c 'if [ -e \"${GOODALL_CONFIG_DIR:-$HOME/.config/goodall}/hooks-off\" ] || [ ! -x \"$1\" ]; then echo {}; exit 0; fi; answer=$(exec 3<&0; \"$@\" <&3 3<&- & p=$!; exec 3<&-; (sleep 5; kill $p) >/dev/null 2>&1 </dev/null & w=$!; wait $p 2>/dev/null; s=$?; kill $w 2>/dev/null; exit $s); if [ $? -eq 0 ] && [ -n \"$answer\" ]; then printf \"%s\\n\" \"$answer\"; else echo {}; fi; exit 0' goodall-hook /usr/local/goodall/bin/goodall hook antigravity PreInvocation" }
    ],
    "SessionStart": [
      { "type": "command", "command": "<the same> SessionStart" }
    ],
    "PostToolUse": [
      { "matcher": "*", "hooks": [{ "type": "command", "command": "<the same> PostToolUse" }] }
    ],
    "Stop": [
      { "type": "command", "command": "<the same> Stop" }
    ]
  }
}
```

Do not add goodall to `PreToolUse`: Antigravity takes a `PreToolUse` answer
that makes no decision as a refusal, and would block every tool.

## Checking it

`goodall doctor` checks, under "Antigravity", that the file has goodall's
entry with a hook on each event above, that it is not turned off with
`"enabled": false`, and that it was written in the fail-open form above.
Whether the goodall it names starts is checked under "Claude Code", for the
goodall Claude Code's hooks name, which onboarding makes the same one. It warns rather than fails, because goodall cannot tell
whether Antigravity is used in the account.

In the eval account, with no work block active, send Antigravity any
prompt. It should be refused with a message telling you to choose Record
work block from goodall's menu bar icon, or run `goodall start`. Do either,
open a new conversation, send the prompt again,
and it should go through; `goodall status --json` then lists the
conversation under `antigravity_conversation_ids`.

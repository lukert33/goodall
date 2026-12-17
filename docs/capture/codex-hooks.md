# Codex hooks for goodall

Codex runs `goodall hook codex <event>` when each of its hooks fires: the
`codex` command line and the Codex inside the ChatGPT desktop app both run
hooks through the same engine. That the desktop window runs these hooks is
inferred, not seen: the spike of 2026-12-17 drove `codex exec` and
`codex app-server`, which the desktop app uses, and never the window
itself. This page shows the hooks file and what
Codex does with it. `goodall onboard` does not install it yet, and
`goodall doctor` does not check it yet: both are the setup seat's to build,
from what this page says must be true. The Claude Code counterpart is
[claude-code-hooks.md](claude-code-hooks.md), and the Antigravity one is
[antigravity-hooks.md](antigravity-hooks.md).

## What each hook does

| Event | What goodall does | Can it stop Codex? |
| --- | --- | --- |
| `UserPromptSubmit` | The prompt gate. With a work block active it records a heartbeat naming the Codex thread and the prompt goes through. Otherwise it refuses the prompt before the model is called and says what to do, usually to choose Record work block from goodall's menu bar icon or run `goodall start`. After you chose to pause or stop, and until you record again, it lets the prompt through and records nothing, as Claude Code's gate does. | Yes: it refuses the prompt. |
| `SessionStart` | Records a heartbeat when a thread starts or is resumed. | Never. |
| `PostToolUse` | Records a heartbeat after each tool call. Never seen firing: the spike's model made no tool calls. | Never. |
| `Stop` | Records a heartbeat when the agent finishes a turn. | Never. |
| `SessionEnd` | Records a heartbeat when a thread ends. | Never. |

Heartbeats are recorded only while a work block is active, and each one
names its thread as `codex_thread_id`. The work block's record still lists
its threads in `codex_thread_ids` from Codex's own files as the work block
ends ([record-schemas.md](record-schemas.md)), whether or not the hooks
ran. In mixed account mode the gate is off, as for Claude Code (ADR 0021).

Hooks copy nothing. Codex's threads are copied when a work block ends
([source-applications.md](source-applications.md)).

## What to know before relying on the gate

Each of these was seen with codex-cli 0.177.1, the one inside the ChatGPT
app, on 2026-12-17 (`bd memories codex-hooks-spike`), or read in Codex's
source.

- **Codex runs a hook only once it is trusted, and says nothing when it is
  not.** Every hook needs its own trust, kept in Codex's `config.toml` as a
  hash of the hook's event, matcher, command and timeout. A hook with no
  trust, or whose command has changed since it was trusted, is skipped
  without a word, and every prompt goes through. A hook in a project's
  `.codex/hooks.json` also needs the project trusted. A person trusts hooks
  in Codex's `/hooks` screen; a program can do the same through
  `codex app-server`, asking `hooks/list` for each hook's `currentHash` and
  writing it with `config/batchWrite` under `hooks.state`, which is what
  that screen does. Hooks from the system's own Codex settings
  (`/etc/codex`) or from a management profile need no trust.
- **A broken goodall never holds up a prompt.** Codex refuses a prompt only
  when a hook exits 2 with words on standard error, or answers with a
  `decision` of `block` and a reason. A hook that cannot be started, exits
  with any other code, exits 2 with nothing on standard error, or runs
  past its timeout is reported as failed, and the prompt goes through.
  Goodall's hook command adds the same `/bin/sh` script as Claude Code's,
  which also lets the prompt through when goodall is missing, takes longer
  than 5 seconds, or the hooks-off file exists, and goodall itself lets a
  prompt through with a notice when it is not set up or hits an unexpected
  problem. Only goodall, running and finding no work block, refuses a
  prompt.
- **The hooks-off file turns goodall's hooks off.** While
  `~/.config/goodall/hooks-off` exists, every goodall hook does nothing,
  here and in Claude Code ([claude-code-hooks.md](claude-code-hooks.md#when-goodall-itself-is-missing-or-broken)).
- **A refused prompt leaves no trace.** Neither the prompt nor the refusal
  is written to the thread's file, so there is nothing to send again in a
  new thread, and nothing for goodall to copy. The thread itself is still
  created, with Codex's own opening records.
- **Text a hook prints goes to the model.** Codex adds plain text on a
  hook's standard output to the model's context, so goodall's hooks print
  nothing there, except a notice as a JSON `systemMessage`, which Codex
  shows to you and does not send to the model.
- **Where the refusal is shown.** `codex exec` shows only that the hook
  blocked the prompt, not goodall's words. Through `codex app-server`,
  which the desktop app uses, the words reach the app with the blocked
  hook. What the desktop window shows was not checked.

## The file

Codex's hooks file for an account is `~/.codex/hooks.json`, or
`$CODEX_HOME/hooks.json` when `CODEX_HOME` is set. It names goodall where
the administrator install puts it, `/usr/local/goodall/bin/goodall`; if
goodall is installed somewhere else, put the full path that
`command -v goodall` prints in the eval account in its place.

Each command is the same short `/bin/sh` script as Claude Code's, around
`goodall hook codex <event>`. Only `UserPromptSubmit` is shown in full;
each of the others is the same command with its own event's name at the
end. `timeout` is in seconds.

```json
{
  "hooks": {
    "UserPromptSubmit": [
      { "hooks": [{ "type": "command", "timeout": 10, "command": "/bin/sh -c 'if [ -e \"${GOODALL_CONFIG_DIR:-$HOME/.config/goodall}/hooks-off\" ] || [ ! -x \"$1\" ]; then exit 0; fi; exec 3<&0; \"$@\" <&3 3<&- & p=$!; exec 3<&-; (sleep 5; kill $p) >/dev/null 2>&1 </dev/null & w=$!; wait $p 2>/dev/null; s=$?; kill $w 2>/dev/null; if [ $s -eq 2 ]; then exit 2; fi; exit 0' goodall-hook /usr/local/goodall/bin/goodall hook codex UserPromptSubmit" }] }
    ],
    "SessionStart": [
      { "hooks": [{ "type": "command", "timeout": 10, "command": "<the same> SessionStart" }] }
    ],
    "PostToolUse": [
      { "hooks": [{ "type": "command", "timeout": 10, "command": "<the same> PostToolUse" }] }
    ],
    "Stop": [
      { "hooks": [{ "type": "command", "timeout": 10, "command": "<the same> Stop" }] }
    ],
    "SessionEnd": [
      { "hooks": [{ "type": "command", "timeout": 10, "command": "<the same> SessionEnd" }] }
    ]
  }
}
```

Then trust each hook, in Codex's `/hooks` screen or as described above.

## Checking it

In the eval account, with no work block active, send Codex any prompt. It
should be refused with a message telling you to choose Record work block
from goodall's menu bar icon, or run `goodall start`. If the prompt goes
through instead, the hooks are probably not trusted: open `/hooks` in
`codex` and look for goodall's. Start a work block and send the prompt
again, and it should go through.

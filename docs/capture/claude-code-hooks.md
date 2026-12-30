# Claude Code hooks for goodall

Claude Code runs `goodall hook <event>` when each of its hooks fires. This
page shows the settings that make it do so. `goodall onboard --answers`
installs them for you, beside anything already in the file
([answers-file.md](../setup/answers-file.md)); this page is also for a person
setting up an eval account by hand. Antigravity's hooks, which share the
same prompt gate, are in [antigravity-hooks.md](antigravity-hooks.md).

## What each hook does

| Event | What goodall does | Can it stop Claude Code? |
| --- | --- | --- |
| `UserPromptSubmit` | The prompt gate. With a work block active, it records a heartbeat linking the Claude session and the prompt goes through, even when it cannot read what Claude Code sent (see below). Otherwise it refuses the prompt and says what to do, usually to choose Record work block from goodall's menu bar icon or run `goodall start`. After you chose to pause or stop (`goodall pause`, `goodall stop`), and until you record again, it lets the prompt through and records nothing. | Yes: it refuses the prompt. |
| `PostToolUse` | Records a heartbeat after each tool call, so a long reply still shows the work block was active. | Never. |
| `Stop` | Records a heartbeat when Claude finishes a reply. | Never. |
| `SessionEnd` | Records a heartbeat when the Claude session ends. | Never. |
| `SessionStart` | Records a heartbeat when a Claude session starts or resumes, linking it to the work block before the first prompt. | Never. |

Heartbeats are recorded only while a work block is active, and never for
a session goodall started itself (see [A Claude Code session goodall starts
itself](#a-claude-code-session-goodall-starts-itself)).

The table describes **dedicated account mode**, which is what goodall uses
unless local settings say otherwise. In **mixed account mode**
(`account_mode = "mixed"` in local settings, ADR 0021) the prompt gate is
off; see [When the prompt gate refuses a prompt](#when-the-prompt-gate-refuses-a-prompt).

Hooks copy nothing. Agent sessions are copied when a work block ends, the
same way for every agent app (ADR 0019): `goodall stop`, or the
next `goodall start` or `goodall status` after a work block nobody stopped,
copies every Claude session that has a record inside the work block, byte
for byte, into `transcripts/` in the log directory, in the same folder
layout as Claude Code's own `projects` folder (ADR 0015). Goodall copies
everything Claude Code keeps for such a Claude session: the transcript and
the whole of the session's folder beside it, subagent transcripts and tool
results included. From the rest of Claude Code's folder it copies one
thing and nothing else: the Claude session's file-edit backups,
`file-history/<session id>/`. These go into `claude-config/` in the log
directory, in a folder named after Claude Code's folder
(`-Users-ada--claude` for `/Users/ada/.claude`), at the same paths as in
Claude Code's folder. Settings, credentials and everything else there are
never read. Goodall copies nothing that several Claude sessions share
(ADR 0034): not the prompt history, `history.jsonl`, and not a project's
memory, `MEMORY.md` and `memory/`, because both hold what was written
outside a work block. `docs/capture/what-a-work-block-records.md` draws
what is recorded and what is not. A copy that fails is a warning, and goodall tries
again each time you run `goodall start`, `goodall stop` or `goodall status`.
What the copied record is known to lack is in `docs/capture/source-applications.md`.

One exception: `goodall timeline` asked about a work block that is still
running copies, for that moment only, every agent session with a record
since the block began (with its Claude file-edit backups), and fetches
ActivityWatch's window activity, into a scratch folder,
`timeline/active-work-block/` in the log directory. It builds the timeline
there and then deletes the folder. The log directory's own copies are left
untouched; those are still made when the work block ends.

Goodall finds Claude Code's session files wherever Claude Code keeps them,
with nothing for you to set. The hooks run inside Claude Code, so they know
where it writes, and every hook but the prompt gate notes that folder in
`transcript-sync/claude-config-folders.json` in the log directory.
`goodall start`, `goodall stop` and `goodall status` then look in every
folder noted there, as well as `~/.claude` and the folder your terminal's
own settings point to.

## The settings

Add this to the eval account's Claude Code user settings,
`~/.claude/settings.json`, merging it with any `hooks` already there. It
names goodall where the administrator install puts it,
`/usr/local/goodall/bin/goodall`; if goodall is installed somewhere else,
put the full path that `command -v goodall` prints in that account in its
place. A full path is used because Claude Code may run hooks without the
folders your terminal adds to `PATH`.

Only the `UserPromptSubmit` hook is shown in full; each of the others is
the same command with its own event's name at the end:

```json
{
  "hooks": {
    "UserPromptSubmit": [
      { "hooks": [{ "type": "command", "timeout": 10, "command": "/bin/sh -c 'if [ -e \"${GOODALL_CONFIG_DIR:-$HOME/.config/goodall}/hooks-off\" ] || [ ! -x \"$1\" ]; then exit 0; fi; exec 3<&0; \"$@\" <&3 3<&- & p=$!; exec 3<&-; (sleep 5; kill $p) >/dev/null 2>&1 </dev/null & w=$!; wait $p 2>/dev/null; s=$?; kill $w 2>/dev/null; if [ $s -eq 2 ]; then exit 2; fi; exit 0' goodall-hook /usr/local/goodall/bin/goodall hook UserPromptSubmit" }] }
    ],
    "PostToolUse": [
      { "matcher": "*", "hooks": [{ "type": "command", "timeout": 10, "command": "<the same> PostToolUse" }] }
    ],
    "Stop": [
      { "hooks": [{ "type": "command", "timeout": 10, "command": "<the same> Stop" }] }
    ],
    "SessionEnd": [
      { "hooks": [{ "type": "command", "timeout": 10, "command": "<the same> SessionEnd" }] }
    ],
    "SessionStart": [
      { "hooks": [{ "type": "command", "timeout": 10, "command": "<the same> SessionStart" }] }
    ]
  }
}
```

## When goodall itself is missing or broken

Goodall's hooks must never stop your work because goodall is missing,
broken or set up wrong. So each command is a short `/bin/sh` script around
`goodall hook <event>` that:

- does nothing, and lets the prompt through, when the goodall it names is
  not there or cannot be run (removed, moved, or an update half done);
- does nothing while the **hooks-off file**, `~/.config/goodall/hooks-off`,
  exists;
- otherwise runs goodall, and passes on only goodall's own refusal (exit 2);
  a crash or any other error lets the prompt through.

A goodall that hangs is stopped after 5 seconds, and the prompt goes
through; Claude Code's own `timeout` beside each hook, 10 seconds, is a
second line.

This was tested by hand on 2026-12-16 in Claude Code 2.1.326's command
line, both with `claude -p` and in a session a person types into, with
the hooks in a project's settings and stand-ins for goodall (goodall-td0i).
A missing goodall, one that exits 1, one that hangs and the hooks-off file
each let the prompt through; the hang added about 5 seconds. A refusal
(exit 2) stopped the prompt. Claude Code then shows
`UserPromptSubmit operation blocked by hook:`, the whole command above in
square brackets, goodall's own words after it, and the prompt. What goodall
writes to standard error when it lets a prompt through is shown nowhere,
not even in the detailed transcript (ctrl+o), and does not reach the model.
The desktop app's Code tab was not tested.

**To turn every goodall hook off at once**, in Claude Code and Antigravity
alike, without editing any settings, run this in Terminal:

```sh
touch ~/.config/goodall/hooks-off
```

Every refusal names this file. While it exists, goodall records no
heartbeats and checks no prompt, and `goodall doctor` fails until you
remove it (`rm ~/.config/goodall/hooks-off`). Agent sessions are still
copied when a work block ends, but a work block with no heartbeat for
3 hours ends by itself, at the last one.

So it is never forgotten: `goodall start` and `goodall status` warn while
it exists, `goodall status --json` says `"hooks_off": true`, the menu bar
icon shows a line under its status line, `goodall onboard` warns and
leaves the file alone, and `goodall teardown` removes it.

Hooks written by a goodall older than this have no script around them;
`goodall doctor` warns about them, and running `goodall onboard` again
rewrites them. Before removing or moving goodall, run `goodall teardown`,
which takes goodall's hooks out first.

Each command names its event on purpose. Goodall reads the event from the
command, not from what Claude Code sends, so the prompt gate knows it is the
gate even when that input cannot be read, and still refuses the prompt when
no work block is active.

## When the prompt gate refuses a prompt

Which account mode applies is read from local settings on every prompt
(`account_mode`; left out, it means dedicated).

| What goodall finds | Dedicated account mode | Mixed account mode |
| --- | --- | --- |
| goodall is missing or cannot run, or the hooks-off file exists | Goes through, nothing recorded | The same |
| Local settings are missing or cannot be read | Goes through, with a notice saying what to fix | The same |
| The log directory cannot be reached | Goes through, with a notice saying what to fix | Goes through, nothing recorded |
| No work block is active, because one has never been started, or recording ended by the time limit, the idle limit or signing out | Refused | Goes through, nothing recorded |
| No work block is active, because you chose `goodall pause` or `goodall stop` (from the menu bar icon or in Terminal), and you have not recorded since | Goes through, nothing recorded | Goes through, nothing recorded |
| An unexpected error inside goodall | Goes through, with a notice saying what to fix | Goes through, nothing printed |
| A work block is active | Goes through, with a heartbeat | The same |
| A work block is active but what Claude Code sent cannot be read | Goes through, with a notice (next section) | The same |
| A work block is active but its telemetry receiver has stopped | Goes through, with a notice (below) | The same |

In mixed account mode the macOS user account is also used for things that
are not the eval, so goodall never stops a prompt for want of a work block,
and outside a work block the hooks write nothing at all: no heartbeat, no
note of a hook problem, not even where Claude Code keeps its files. While a
work block is active the hooks behave exactly as in dedicated account mode.
Work done outside a work block is simply not recorded.

In dedicated account mode the gate refuses only when recording stopped
without your choosing it (goodall-t2b1, ADR 0021 as amended 2026-12-15).
Once you have chosen to pause or stop, you know goodall is not recording,
and refusing your prompts then would only get in your way. When recording
ends by the time limit, the idle limit or signing out, you may not know,
so the refusal tells you. A stop made by a script or schedule
(`goodall stop --background script`) counts as your choice, since it was
set up to stop recording. Goodall knows you chose because `goodall pause`
leaves `work-blocks/pause.json` and `goodall stop` leaves
`work-blocks/stopped.json` in the log directory; starting a work block
removes both. The gate only checks that one of them is there, so a file
goodall cannot read still lets the prompt through. A work block whose
marker is still in place, having reached its time limit or the idle limit
without anything closing it yet, keeps the gate closed whatever was chosen
before it.

## When goodall cannot read what Claude Code sends

A newer Claude Code may change the details it sends with each hook. So that
this never blocks every prompt in an eval account until goodall is updated,
the prompt gate lets a prompt through, while a work block is active, even
when it cannot read those details (nothing sent, not JSON, no Claude session
id, or one that is not a session id). In that case goodall:

- records a heartbeat that names no Claude session, so the work block still
  shows activity;
- notes the moment, the event, the work block and which of those four went
  wrong (never anything Claude Code sent, which holds your prompt) in
  `hook-problems/hook-problems.ndjson` in the log directory;
- shows you one sentence inside Claude Code, through the hook's JSON
  `systemMessage`, saying the prompt was sent but not linked and to tell the
  researcher; and
- warns once in the next `goodall status`, `goodall start`, `goodall stop`
  or `goodall pause` whose output a person reads, then files the note in
  `hook-problems/reported/`. One the menu bar icon runs, or one run with
  `--background`, leaves the note for the next.

The Claude session is still copied when the work block ends, because it has
a record inside the work block. Listing it in the work block's record
afterwards is done by time: its prompts fall inside the work block, at the
moments noted. No goodall command does that yet.

With no work block active, unreadable details change nothing: the prompt is
refused as usual. (In mixed account mode it is not; see the table above.)

## A Claude Code session goodall starts itself

ADR 0038 lets goodall start your own Claude Code without a window, through
its runner, when you ask for something a model writes, such as the
model-written part of a work block summary (being built in goodall-k8h.7,
"Model-written part of a work block summary"). This section describes what
capture does for such a session. That session's hooks
are goodall's hooks too, so the prompt gate has to let it through when no
work block is active, and must not count it as your work when one is.

Before it starts the program, goodall chooses the session's id, passes it
with `--session-id`, and sets the environment variable
`GOODALL_STARTED_SESSION` to the same id. It also writes a record,
`goodall-started-sessions/<session id>.json` in the log directory:

```json
{"schema_version": 1, "app_family": "Claude", "agent_session_id": "0f6c1d2e-3a4b-4c5d-8e9f-a0b1c2d3e4f5", "started_at": "2026-12-07T18:00:00Z", "purpose": "work_block_summary", "work_block_id": "20261207T175000Z-ada-lovelace-0a1b2c3d"}
```

`work_block_id` is the work block the session is about, or `null` when it
is about none, so that deleting a work block can find what goodall gave a
model about it.

The record is lasting. What opens the gate is not: a second note,
`transcript-sync/goodall-started-session-runs/<session id>.json`, says the
run is under way and names the goodall process that started the program.
Goodall removes it as soon as the program exits.

```json
{"schema_version": 1, "agent_session_id": "0f6c1d2e-3a4b-4c5d-8e9f-a0b1c2d3e4f5", "started_at": "2026-12-07T18:00:00Z", "process_id": 4242}
```

A hook belongs to the run goodall started when the variable names its
session, the record is there, the run's note is there, the goodall process
the note names is still alive and runs as this account, and the run
started less than an hour ago.
For such a hook goodall:

- lets one prompt through, with or without a work block, and prints
  nothing. Passing leaves an empty `<session id>.prompt` beside the run's
  note, and a second prompt under the same id is not goodall's, even while
  the run is under way;
- records no heartbeat on any event, so the session is not listed among
  the work block's agent sessions and does not keep an idle work block
  alive;
- on that prompt, puts back the note that the session is still to be
  copied if it is missing, so whatever passes the gate as goodall's is
  copied later, even a session whose record was written by hand.

The mark covers that one run and nothing after it:

| What happens | What the gate does |
|---|---|
| The program exits, and you later resume the session (`claude --resume`) | Gated as any session: refused with no work block, recorded as yours during one. |
| A second prompt arrives under the same session id during the run | Gated as any session. |
| Goodall is stopped before the program exits | The mark ends with the goodall process; the program's next prompt is gated as any session's. |
| The run's note is still there an hour after the run started | The mark has ended. |
| The variable is set but there is no record, or no run's note | Gated as any session. |

A `claude` that a tool inside goodall's session starts inherits the
variable, but has an id of its own, so it meets the gate as any session
does. This marks goodall's sessions honestly; it is not a lock, because
anything in the eval account that can write the log directory could write
the record and the run's note.

The same goes for the record alone, and there it matters more: a record
written by hand that names one of your own sessions would have goodall
copy that session apart from `transcripts/`, so your work would drop out
of the timeline and the Scout export while the record seemed to explain
why. So goodall does not take the record's word when it copies. A session
counts as goodall's only when its transcript begins as one goodall starts
does: its first prompt was written by Claude Code running headless (an
`entrypoint` of `sdk-cli`, which `claude -p` writes; a terminal session
writes `cli`, and the desktop app `claude-desktop`), and the model used
no tool before the next prompt, since goodall runs it with tools off.
Only the beginning is read, so a session goodall started that you resumed
afterwards still counts as goodall's.

A fork of goodall's session counts as goodall's too. `claude --resume <id>
--fork-session` writes a new transcript, under a new id that no record
names, and copies the session's records into it, so it begins with what
goodall gave the model. In a hand test on 2026-12-16 (Claude Code 2.1.326), the
copied records carried the new id, and the one trace of the session they
came from was the copied reply, whose `requestSessionId` named it. A
plain `claude --resume`, without `--fork-session`, wrote to the same file
under the same id. So when a session with records inside a work block
names, in its beginning, a session a record says goodall started, and
begins as goodall's does, goodall copies it apart with goodall's
sessions, never into `transcripts/`, and deleting that work block
deletes that copy too. What you did in the fork after its beginning goes
with it, as it does in a session of goodall's you resumed. If a later
Claude Code stops writing `requestSessionId`, a fork is copied as yours.

A session that a record names but that does not begin this way is copied
as yours: into `transcripts/` with the work block it was used in, and
nowhere if it was used in none. Goodall also leaves a note,
`transcript-sync/goodall-started-sessions-not-matching/<session id>.json`,
and `goodall start`, `goodall stop` and `goodall status` warn, naming the
record, until someone deletes the note. One case still passes the check: a
headless run of your own, of one prompt with tools off, begins exactly as
goodall's does, so a record naming it would still keep it apart, with
anything done in it after resuming it.

If you resume goodall's session during a work block, your work in it
leaves heartbeats like any other, and the session is copied again when
the work block ends. That copy still goes in
`goodall-started-session-copies/`, not `transcripts/`, because the
session opens with what goodall gave the model. So work you do in a
session goodall started is recorded, but is not in the Scout export, and
the timeline holds only one entry saying goodall started the session
(`docs/attribution/timeline.md`, rule 3 of the record repo). Deleting that work block with `goodall delete` deletes the
session's copies, like those of any session you worked in during it
(`docs/capture/source-applications.md`). Goodall knows such a session
only by its id and by the heartbeats your work leaves. A resume that
Claude Code gives a new session id (`--fork-session`) is known by the
session it names in its beginning (above): it is copied into
`goodall-started-session-copies/` too, is not in the Scout export, and
has no entry of its own in the timeline.

Goodall still needs to be set up and its log directory reachable: without
them the prompt is refused as usual.

The session is copied whole and byte for byte, like any other, but, once
its transcript bears out its record (above), into a
folder of its own, `goodall-started-session-copies/`, laid out inside as
the log directory is (`transcripts/`, `claude-config/`). It is never put in
`transcripts/`, because what goodall gives the model may hold a note's
prose, and the Scout export reads `transcripts/` whole (ADR 0031). For the
same reason a work block's copying leaves it out, even when it ran inside
the block, and leaves its note in place, since it may still be running.
Whatever started it copies it when it ends, whether or not a work block
was active. Only that session is copied: a session of yours
running at the same moment outside a work block is not. A note in
`transcript-sync/goodall-started-sessions-to-copy/` stays until the copy
succeeds. If goodall stopped before copying, the next `goodall start`,
`goodall stop` or `goodall status` an hour or more after the session
started copies it, without counting it among a work block's copies, and
removes the run's note. A
session that wrote nothing goodall can find (the program never ran) is
warned about for a day and then no longer looked for. The record stays, so
the timeline and every analysis can tell the session was goodall's.

Deleting the work block a session is about (`goodall delete`) deletes the
session's copies and its note, and lists it as never to be copied again;
its record stays (docs/capture/source-applications.md, "Deleting what one
work block captured").

This holds in mixed account mode too: the session is goodall's own work,
done because you asked for it, so it is recorded and copied even outside a
work block.

## Telling Claude Code where to send its telemetry

Claude Code sends telemetry nowhere unless told, and drops it silently when
nothing listens. `goodall onboard` writes these entries into the `env` table
of the same user settings file as the hooks, keeping every other entry (a
value of your own for one of these names is replaced, and the plan says so):

```json
"env": {
  "CLAUDE_CODE_ENABLE_TELEMETRY": "1",
  "OTEL_LOGS_EXPORTER": "otlp",
  "OTEL_METRICS_EXPORTER": "otlp",
  "OTEL_EXPORTER_OTLP_PROTOCOL": "http/json",
  "OTEL_EXPORTER_OTLP_ENDPOINT": "http://127.0.0.1:48318"
}
```

The port is fixed (ADR 0041) because the settings are read when a Claude
Code session starts, and `goodall start` starts every work block's receiver
on that port. Start a new Claude Code session after onboarding: one already
running keeps the settings it started with. `goodall doctor` warns, naming
the entries and never their values, when the file does not hold them.

Every telemetry event Claude Code sends carries your email address
(`user.email`), your account id (`user.account_uuid`) and your organization
id (`organization.id`), and goodall's receiver keeps it verbatim in the
work block's raw records. Those details never reach a Scout or metadata
export. Claude Code can also put prompt text and tool content into its
telemetry when `OTEL_LOG_USER_PROMPTS`, `OTEL_LOG_TOOL_DETAILS` or
`OTEL_LOG_TOOL_CONTENT` is turned on (set to `1`, `true`, `yes` or `on`,
in any case). Goodall never sets those
three, and `goodall doctor` warns when any of them is turned on, in the
`env` table of this settings file or in the environment doctor runs in,
and says how to remove it.

## When goodall's telemetry receiver has stopped

`goodall start` also starts goodall's telemetry receiver for the work block,
and shows the port it listens on (goodall's fixed port unless `--telemetry-port` chooses another, which Claude Code's settings do not name).
Claude Code drops its telemetry silently when nothing is listening, so the
prompt gate checks, before each prompt, that the receiver is still running.
It does so without running any program or making any network call: the
receiver holds a lock on its receipt log for as long as it runs, and the
hook only tries that lock. When the receiver has stopped, the prompt still
goes through, and goodall:

- notes the moment in `work-blocks/receiver-down/<work block id>.jsonl` in
  the log directory;
- the first time only, shows you one sentence inside Claude Code, through
  `systemMessage`, saying to run `goodall start`, which starts the receiver
  again on the same port without starting a new work block;
- warns in `goodall status`; and
- records the work block's telemetry as `incomplete` (or `missing`, if none
  arrived at all) when it ends.

Transcripts are copied as usual throughout.

Claude Code puts the person's email address (`user.email`), account id
(`user.account_uuid`) and organization id (`organization.id`) on every
telemetry record, and the receiver keeps them verbatim in the log
directory, readable by this macOS user account only. Telemetry's account
details are never exported: `tests/export/test_export_scout.py` and
`tests/export/test_export_metadata.py` fail if any of them reaches the
Scout or metadata export (`docs/export/scout-export.md`,
`docs/export/metadata-export.md`).

## How a Claude session ends

Observed on 2026-12-16 with Claude Code 2.1.326, in an interactive session
(not `-p`) driven under tmux, with a hook on each event that logged what
Claude Code sent (goodall-fs9.9, "Human test: how a Claude session ends,
and blocked prompts"). The `reason` field of what `SessionEnd`
receives:

| How the session ended | `SessionEnd` fired? | `reason` |
| --- | --- | --- |
| `/exit` | Yes | `prompt_input_exit` |
| Ctrl-C, pressed twice | Yes | `prompt_input_exit` |
| Ctrl-D, pressed twice (a second press more than a few seconds later starts over) | Yes | `prompt_input_exit` |
| The terminal closed (`tmux kill-session` or `tmux kill-pane`, which send SIGHUP) | Yes | `other` |
| `/clear` | Yes | `clear` |

In every case the `SessionEnd` hook ran to the end and wrote its log line,
including when the terminal closed. `/clear` does not end the process: the
`SessionEnd` with reason `clear` is followed at once by a `SessionStart`
with `source` `clear` and a new session id, and the new session gets a
transcript file of its own. Sessions started normally have `source`
`startup`. So a work block may see two Claude session ids from one terminal,
and the first one's `SessionEnd` does not mean the person stopped working.

### What a refused prompt looks like

When `UserPromptSubmit` exits 2, the terminal shows Claude Code's notice, the
hook's command, what the hook wrote on standard error, and the prompt:

```
⏺ UserPromptSubmit operation blocked by hook:
  [<the hook's command>]: <what the hook wrote on standard error>
  Original prompt: <the prompt>
```

The typed text stays in the input box, ready to send again, and Claude is
never called. The transcript
(`~/.claude/projects/<project folder>/<session id>.jsonl`) keeps the refused
prompt only inside that notice: one entry with `"type": "system"`,
`"subtype": "informational"` and `"level": "warning"`, whose `content` is
the same text as on screen, prompt included. There is no `"type": "user"`
entry for it, and the transcript's `last-prompt` entry still names the
prompt before it.

## When the Mac sleeps or restarts

Closing the lid or letting the Mac sleep does not end a Claude session.
The session's process waits through the sleep and goes on in the same
transcript file, with the same session id, when the Mac wakes. No
`SessionEnd` or `SessionStart` hook runs. A turn that was running carries on
after the wake. A tool call that was running when the Mac slept gets its
result written after the wake. A model request the sleep cut short leaves an
assistant entry whose text begins `API Error: Your computer went to sleep
mid-response`, and the turn then goes on.

The transcript is left intact: no line is lost or cut short. Nothing is
written while the Mac sleeps, with one exception. A scheduled task in the
Claude desktop app can start during a dark wake while the lid is still
closed, and its entries carry those times.

When a work block is open across a long sleep, goodall closes it as
`inferred`, ending at the last heartbeat before the sleep. A turn that
carries on after the wake falls outside that work block.

An orderly restart does end the session's process. After the restart, the
Claude desktop app resumed the session in the same transcript file, and
`SessionStart` ran with the source `resume`. Those hook entries carry times
earlier than the line written just before them, so the times in a
transcript are not always in file order. Whether `SessionEnd` ran at the
restart is not known, because no work block was open to record it.

Seen on the development Mac between 2026-12-11 and 2026-12-16 with Claude
Code 2.1.326, by setting pmset's log of sleeps and wakes against the
transcripts and heartbeats of that time (goodall-fs9.8). These were three
lid closes, three low-battery sleeps of up to six hours, and one restart. A
forced power-off was not tested. A session killed with `SIGKILL` runs no
hooks (goodall-fs9.1).

## Exit codes Claude Code sees

- `0`: carry on. Every event except `UserPromptSubmit` always exits 0, even
  when goodall finds something wrong, so a problem in goodall never gets in
  the way of a tool call or keeps Claude from finishing a reply.
  `UserPromptSubmit` exits 0 when it lets a prompt through; if it could not
  read what Claude Code sent, or has just found the telemetry receiver
  stopped, it also prints one JSON object,
  `{"systemMessage": "..."}`, on standard output and nothing else, because
  Claude Code adds any other text there to Claude's context.
- `2`: refuse this prompt, with the reason on standard error. Only
  `UserPromptSubmit` returns it. This is Claude Code's code for refusing a
  prompt; goodall's own commands use 3 for "the prompt gate is closed"
  (AGENTS.md), but Claude Code would let a prompt through on 3.
- `1`: neither the hook command nor what Claude Code sent names an event
  goodall handles. Goodall prints nothing, so nothing reaches Claude, and
  Claude Code carries on. The moment is noted in
  `hook-problems/hook-problems.ndjson` in the log directory (when goodall is
  set up and the log directory can be reached), and the next
  `goodall status`, `start` or `stop` warns once that the hook settings need
  checking against this page.

A command written as a bare `goodall hook`, with no event, still works: goodall
takes the event from `hook_event_name` in what Claude Code sends, and behaves
exactly as if it had been named. When both name an event and they disagree,
the command line wins. A command naming an event goodall does not handle,
such as `goodall hook PreToolUse`, leaves a heartbeat, exits 0 silently, and
is noted the same way.

## Checking it works

`goodall doctor` checks the user settings above: that each of the five
events has a `goodall hook <event>` command, that hooks are not turned off
with `disableAllHooks`, and that the goodall each command names starts
(it runs `goodall --version`). It reads only `hooks` and `disableAllHooks`
from the file and never shows anything written there. Hooks in a project's
own `.claude` folder do not count, because they apply only inside that
project.

In the eval account, with no work block active, send Claude Code any prompt.
It should be refused with a message telling you to choose Record work block
from goodall's menu bar icon, or run `goodall start`. Do either, send the
prompt again, and it should go through.

In mixed account mode the first prompt goes through too. To check the hooks
there, run `goodall start`, send a prompt, and look for the Claude session
under `claude_session_ids` in `goodall status --json`.
